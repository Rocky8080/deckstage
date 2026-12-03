#!/usr/bin/env python3
"""Compare a real DeckStage DOM with the OOXML of its real editable PPTX.

    python3 tools/export_fidelity_audit.py --index decks/my-deck/index.html \
        --out-dir exports/fidelity/my-deck --render-pptx
    python3 tools/export_fidelity_audit.py --index decks/my-deck/index.html \
        --pptx exports/my-deck.pptx --out-dir exports/fidelity/my-deck

Exit 1 means a structural or independently rendered baseline mismatch. Exit 2
means requested rendered baseline coverage is unavailable. Other visual details
still need review. The oracle is the real DOM, actual OOXML and actual rendered
PDF font origins, never the exporter's model. PDF baselines describe LibreOffice,
not every PowerPoint renderer.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import quote
import xml.etree.ElementTree as ET
import zipfile

import _platform

ROOT = Path(__file__).resolve().parent.parent
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
DESIGN_W, DESIGN_H = 1600, 900

COLLECT_DOM = r"""() => {
  const rgba = value => {
    const m = /^rgba?\(([^)]+)\)$/.exec(value || '');
    if (!m) return null;
    const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
    return {color:p.slice(0,3).map(v=>Math.round(v).toString(16).padStart(2,'0')).join('').toUpperCase(), alpha:p.length>3?p[3]:1};
  };
  const px = value => Number.parseFloat(value)||0;
  const alpha = (color, opacity) => color ? {...color,alpha:color.alpha*opacity} : null;
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
  const output = [];
  for (const slide of document.querySelectorAll('.slide')) {
    const sr = slide.getBoundingClientRect(), kx = 1600/sr.width, ky = 900/sr.height;
    const box = r => ({x:(r.left-sr.left)*kx,y:(r.top-sr.top)*ky,w:r.width*kx,h:r.height*ky});
    const ignored = el => !!el.closest('.notes,[data-pptx-skip],.no-export,.pptx-skip');
    const visible = el => {
      if (ignored(el)) return false;
      for (let n=el;n && n!==slide.parentElement;n=n.parentElement) {
        const c=getComputedStyle(n);
        if(c.display==='none'||c.visibility==='hidden'||px(c.opacity)<0.05)return false;
      }
      const r=el.getBoundingClientRect();
      return r.width>0 && r.height>0;
    };
    const label = el => (el.id?'#'+el.id:el.tagName.toLowerCase()+'.'+[...el.classList].slice(0,2).join('.'));
    const item={id:slide.id,title:slide.dataset.title||'',background:rgba(getComputedStyle(slide).backgroundColor),
      background_image:getComputedStyle(slide).backgroundImage,borders:[],rules:[],fills:[],images:[],styles:[],characters:[],text:'',
      notes:[...slide.querySelectorAll('aside.notes')].map(el=>el.textContent.trim()).join('\n'),warnings:[]};
    for (const el of [slide,...slide.querySelectorAll('*')]) {
      if (!visible(el)) continue;
      const cs=getComputedStyle(el), r=el.getBoundingClientRect(), b=box(r), name=label(el);
      let opacity=1;
      for(let n=el;n&&n!==slide.parentElement;n=n.parentElement)opacity*=px(getComputedStyle(n).opacity);
      const sx=el.offsetWidth?r.width/el.offsetWidth*kx:kx, sy=el.offsetHeight?r.height/el.offsetHeight*ky:ky;
      for(const side of ['Top','Right','Bottom','Left']) {
        const width=px(cs['border'+side+'Width']), color=alpha(rgba(cs['border'+side+'Color']),opacity), style=cs['border'+side+'Style'];
        if(width<=0 || !color || color.alpha<0.04 || style==='none'||style==='hidden')continue;
        const horizontal=side==='Top'||side==='Bottom', thickness=width*(horizontal?sy:sx);
        item.borders.push({source:name,side:side.toLowerCase(),style,color:color.color,alpha:color.alpha,width:thickness,
          axis:horizontal?'h':'v',x1:horizontal?b.x:(side==='Left'?b.x+thickness/2:b.x+b.w-thickness/2),
          y1:horizontal?(side==='Top'?b.y+thickness/2:b.y+b.h-thickness/2):b.y,
          x2:horizontal?b.x+b.w:(side==='Left'?b.x+thickness/2:b.x+b.w-thickness/2),
          y2:horizontal?(side==='Top'?b.y+thickness/2:b.y+b.h-thickness/2):b.y+b.h});
      }
      const bg=alpha(rgba(cs.backgroundColor),opacity);
      if(bg && bg.alpha>=0.04 && cs.backgroundImage==='none') {
        const fill={source:name,...b,color:bg.color,alpha:bg.alpha}; item.fills.push(fill);
        if(Math.min(b.w,b.h)<=4 && Math.max(b.w,b.h)>=16)item.rules.push(fill);
      }
      if(el.tagName==='IMG') {
        const nw=el.naturalWidth,nh=el.naturalHeight,fit=cs.objectFit;
        const content={x:b.x+(px(cs.borderLeftWidth)+px(cs.paddingLeft))*sx,y:b.y+(px(cs.borderTopWidth)+px(cs.paddingTop))*sy,
          w:b.w-(px(cs.borderLeftWidth)+px(cs.borderRightWidth)+px(cs.paddingLeft)+px(cs.paddingRight))*sx,
          h:b.h-(px(cs.borderTopWidth)+px(cs.borderBottomWidth)+px(cs.paddingTop)+px(cs.paddingBottom))*sy};
        let painted={...content};
        if(nw>0 && nh>0 && ['contain','scale-down','none'].includes(fit)) {
          const scale=fit==='none'?1:Math.min(content.w/nw,content.h/nh,fit==='scale-down'?1:Infinity);
          const dw=nw*scale,dh=nh*scale,parts=cs.objectPosition.split(/\s+/);
          const offset=(v,free)=>v&&v.endsWith('%')?px(v)/100*free:px(v);
          painted={x:content.x+offset(parts[0],content.w-dw),y:content.y+offset(parts[1]||'50%',content.h-dh),w:dw,h:dh};
        }
        item.images.push({source:name,...painted,element_box:b,src:el.currentSrc||el.src,fit,natural_width:nw,natural_height:nh,loaded:el.complete&&nw>0});
      }
      if(el.tagName.toLowerCase()==='svg'||(cs.backgroundImage!=='none'&&!cs.backgroundImage.startsWith('radial-gradient')))
        item.warnings.push('Complex image/gradient needs visual review: '+name);
      const own=[...el.childNodes].filter(n=>n.nodeType===Node.TEXT_NODE&&n.textContent.trim());
      for(const node of own) {
        let value=node.textContent;
        if(cs.textTransform==='uppercase')value=value.toUpperCase();
        if(cs.textTransform==='lowercase')value=value.toLowerCase();
        item.text+=value;
        const range=document.createRange();range.selectNodeContents(node);
        const tb=box(range.getBoundingClientRect());
        const original=node.textContent, firstIndex=original.search(/\S/u);
        const firstCharacter=[...original.slice(firstIndex)][0]||'';
        const firstRange=document.createRange();firstRange.setStart(node,firstIndex);firstRange.setEnd(node,firstIndex+firstCharacter.length);
        const firstRect=box(firstRange.getBoundingClientRect());
        const lineTops=[...range.getClientRects()].filter(r=>r.width>0&&r.height>0).map(r=>box(r).y);
        const lines=[];for(const top of lineTops)if(!lines.some(y=>Math.abs(y-top)<0.75))lines.push(top);
        ctx.font=cs.font||`${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        const metrics=ctx.measureText(value);
        const fontScale=900/slide.offsetHeight*(el.currentCSSZoom||1)/(slide.currentCSSZoom||1);
        const leadingPunctuation=/[（［｛〈《「『【〔〖〘〚]/u.test(firstCharacter)?{
          text:firstCharacter,range_width:firstRect.w,nominal_advance:ctx.measureText(firstCharacter).width*fontScale}:null;
        if(leadingPunctuation)leadingPunctuation.trim=leadingPunctuation.nominal_advance-leadingPunctuation.range_width;
        const baseline={y:firstRect.y+metrics.fontBoundingBoxAscent*fontScale,first_range_top:firstRect.y,
          font_bounding_box_ascent:metrics.fontBoundingBoxAscent,font_scale:fontScale,lines:lines.length,
          marker_y:null,marker_delta:null,marker_status:'not-checked'};
        // A zero-height inline box sits on the actual baseline. Never insert
        // it as a flex/grid item, which would introduce a new gap/item.
        if(!/flex|grid|table/.test(cs.display)) {
          const tail=node.splitText(firstIndex+firstCharacter.length),marker=document.createElement('span');
          marker.style.cssText='all:initial!important;display:inline-block!important;width:0!important;height:0!important;padding:0!important;border:0!important;margin:0!important;font-size:0!important;line-height:0!important;vertical-align:baseline!important;';
          tail.parentNode.insertBefore(marker,tail);
          baseline.marker_y=box(marker.getBoundingClientRect()).y;
          baseline.marker_delta=baseline.y-baseline.marker_y;
          baseline.marker_status=Math.abs(baseline.marker_delta)<=0.75?'verified':'mismatch';
          marker.remove();tail.remove();node.textContent=original;
        } else baseline.marker_status='skipped-flex-grid-table';
        let offset=0,previousScript=null;
        for(const character of original) {
          const start=offset;offset+=character.length;
          if(!/\S/u.test(character)||/[\p{Mark}\p{Control}\p{Format}]/u.test(character))continue;
          const cr=document.createRange();cr.setStart(node,start);cr.setEnd(node,offset);
          const cb=box(cr.getBoundingClientRect());
          if(cb.w<=0||cb.h<=0)continue;
          const normalizedCharacter=character.normalize('NFKC');
          // Test punctuation on the original character: NFKC must not turn a
          // compressed fullwidth CJK bracket into a Western glyph-origin gate.
          const western=/[A-Za-z0-9]/.test(normalizedCharacter)||/[\x21-\x7E\u2010-\u2015]/u.test(character);
          const script=/\p{Script=Han}/u.test(normalizedCharacter)?'Han':western?'Western':null;
          const scriptStart=!!script&&script!==previousScript;
          if(script)previousScript=script;
          item.characters.push({source:name,text:character,text_node:item.styles.length,char_index:start,x:cb.x,
            baseline_y:cb.y+metrics.fontBoundingBoxAscent*fontScale,font_size:px(cs.fontSize)*fontScale,
            script,script_start:scriptStart,baseline_verified:baseline.marker_status==='verified',
            baseline_marker_status:baseline.marker_status});
        }
        item.styles.push({source:name,text:value,...tb,font_family:cs.fontFamily,font_size:px(cs.fontSize),font_weight:px(cs.fontWeight),
          italic:cs.fontStyle==='italic',letter_spacing:cs.letterSpacing==='normal'?0:px(cs.letterSpacing),color:alpha(rgba(cs.color),opacity),
          text_align:cs.textAlign,direction:cs.direction,zoom:el.currentCSSZoom||1,baseline,leading_punctuation:leadingPunctuation});
      }
      // Pseudo-elements have no DOM node. Only simple positioned/flex rules are
      // measurable from CSS; all other pseudo content is explicitly review-only.
      for(const pseudo of ['::before','::after']) {
        const ps=getComputedStyle(el,pseudo);
        if(!ps.content||['none','normal'].includes(ps.content)||ps.display==='none'||ps.visibility==='hidden'||px(ps.opacity)<0.05)continue;
        if(ps.backgroundImage && ps.backgroundImage!=='none')item.warnings.push('Pseudo image/gradient requires visual review: '+name+pseudo);
        const pb=alpha(rgba(ps.backgroundColor),opacity*px(ps.opacity)), pw=px(ps.width),ph=px(ps.height);
        if(!pb||pb.alpha<0.04||Math.min(pw,ph)>4||Math.max(pw,ph)<16)continue;
        if(!(ps.position==='absolute'||ps.position==='fixed'||cs.display.includes('flex'))) {
          item.warnings.push('Unmeasurable pseudo rule: '+name+pseudo);continue;
        }
        const pl=b.x+px(cs.borderLeftWidth)*sx,pt=b.y+px(cs.borderTopWidth)*sy;
        const pr=b.x+b.w-px(cs.borderRightWidth)*sx,pbot=b.y+b.h-px(cs.borderBottomWidth)*sy;
        let x,y;
        if(ps.position==='absolute'||ps.position==='fixed') {
          x=ps.left!=='auto'?pl+px(ps.left)*sx:ps.right!=='auto'?pr-px(ps.right)*sx-pw*sx:pl+px(cs.paddingLeft)*sx;
          y=ps.top!=='auto'?pt+px(ps.top)*sy:ps.bottom!=='auto'?pbot-px(ps.bottom)*sy-ph*sy:pt+px(cs.paddingTop)*sy;
        } else {
          const cx=pl+px(cs.paddingLeft)*sx,cy=pt+px(cs.paddingTop)*sy,cw=pr-pl-(px(cs.paddingLeft)+px(cs.paddingRight))*sx,ch=pbot-pt-(px(cs.paddingTop)+px(cs.paddingBottom))*sy;
          x=pseudo==='::before'?cx:cx+cw-pw*sx;
          y=cs.alignItems==='center'?cy+(ch-ph*sy)/2:/end/.test(cs.alignItems)?cy+ch-ph*sy:cy;
        }
        item.rules.push({source:name+pseudo,x,y,w:pw*sx,h:ph*sy,color:pb.color,alpha:pb.alpha});
      }
    }
    output.push(item);
  }
  return output;
}"""


def normalized(text):
    return re.sub(r"[\s\u200b-\u200f\ufeff]+", "", unicodedata.normalize("NFKC", text or "")).casefold()


def significant(text):
    return "".join(c for c in normalized(text) if unicodedata.category(c)[0] in ("L", "N"))


def xml_color(container):
    if container is None or container.find("a:noFill", NS) is not None:
        return None
    fill=container.find("a:solidFill", NS)
    if fill is None:
        return None
    node=fill.find("a:srgbClr", NS)
    if node is None:
        return None
    alpha=node.find("a:alpha", NS)
    return {"color":node.get("val", "").upper(),"alpha":float(alpha.get("val", "100000"))/100000 if alpha is not None else 1}


def resolve_target(part, target):
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), target)).lstrip('/')


def read_pptx(path):
    with zipfile.ZipFile(path) as z:
        pres=ET.fromstring(z.read("ppt/presentation.xml"))
        size=pres.find("p:sldSz",NS)
        if size is None:
            raise ValueError("PPTX lacks slide dimensions")
        sw,sh=int(size.get("cx")),int(size.get("cy"))
        rels=ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        byid={r.get("Id"):r.get("Target") for r in rels}
        parts=[resolve_target("ppt/presentation.xml",byid[s.get('{'+NS['r']+'}id')]) for s in pres.findall("p:sldIdLst/p:sldId",NS)]
        pages=[]
        def geom(xfrm):
            off=xfrm.find("a:off",NS); ext=xfrm.find("a:ext",NS)
            return {"x":int(off.get("x"))/sw*DESIGN_W,"y":int(off.get("y"))/sh*DESIGN_H,
                    "w":int(ext.get("cx"))/sw*DESIGN_W,"h":int(ext.get("cy"))/sh*DESIGN_H}
        for no,part in enumerate(parts,1):
            root=ET.fromstring(z.read(part)); bg=root.find("p:cSld/p:bg/p:bgPr",NS)
            item={"number":no,"part":part,"background":xml_color(bg),"borders":[],"fills":[],"images":[],"text":"","runs":[],"notes":"","warnings":[]}
            if root.find('.//p:grpSp',NS) is not None:
                item['warnings'].append('Grouped shape transforms require visual review; geometry checks cover ungrouped shapes')
            for shape in list(root.findall(".//p:sp",NS))+list(root.findall(".//p:cxnSp",NS)):
                props=shape.find("p:spPr",NS); xf=props.find("a:xfrm",NS) if props is not None else None
                if xf is None:continue
                b=geom(xf); name=shape.find(".//p:cNvPr",NS); name=name.get("name","") if name is not None else ""
                pre=props.find("a:prstGeom",NS); kind=pre.get("prst") if pre is not None else "custom"
                fill=xml_color(props)
                if fill and fill["alpha"]>=0.04:item["fills"].append({**b,**fill,"source":name,"shape":kind})
                line=props.find("a:ln",NS); stroke=xml_color(line)
                if stroke and stroke["alpha"]>=0.04:
                    thickness=int(line.get("w","12700"))/12700/72*DESIGN_W/(sw/914400)
                    dash=line.find("a:prstDash",NS); style=dash.get("val","solid") if dash is not None else "solid"
                    if int(xf.get("rot","0"))%21600000:
                        item["warnings"].append("Rotated outline needs visual review: "+name)
                    elif kind=="line":
                        x1,y1,x2,y2=b["x"],b["y"],b["x"]+b["w"],b["y"]+b["h"]
                        if xf.get("flipH")=="1":x1,x2=x2,x1
                        if xf.get("flipV")=="1":y1,y2=y2,y1
                        item["borders"].append({"source":name,"x1":x1,"y1":y1,"x2":x2,"y2":y2,"width":thickness,"style":style,**stroke})
                    elif kind in ("rect","roundRect"):
                        x,y,w,h=b["x"],b["y"],b["w"],b["h"]
                        for x1,y1,x2,y2 in [(x,y,x+w,y),(x+w,y,x+w,y+h),(x,y+h,x+w,y+h),(x,y,x,y+h)]:
                            item["borders"].append({"source":name,"x1":x1,"y1":y1,"x2":x2,"y2":y2,"width":thickness,"style":style,**stroke})
                tx=shape.find("p:txBody",NS)
                if tx is not None:
                    item["text"]+="".join(t.text or "" for t in tx.findall(".//a:t",NS))
                    for paragraph in tx.findall("a:p",NS):
                        pp=paragraph.find('a:pPr',NS);alignment=pp.get('algn','l') if pp is not None else 'l'
                        mar_left=int(pp.get('marL','0'))/sw*DESIGN_W if pp is not None else 0
                        for run_no,run in enumerate(paragraph.findall("a:r",NS)):
                            text="".join(t.text or "" for t in run.findall("a:t",NS)); rp=run.find("a:rPr",NS)
                            if rp is None:continue
                            latin=rp.find('a:latin',NS);ea=rp.find('a:ea',NS)
                            item["runs"].append({"text":text,"source":name,**b,"font_size":float(rp.get("sz","0"))/100,
                              "bold":rp.get("b")=="1","italic":rp.get("i")=="1","letter_spacing":float(rp.get("spc","0"))/100,
                              "first_run":run_no==0,"text_align":alignment,"margin_left":mar_left,
                              "font_face":latin.get('typeface') if latin is not None else None,"font_face_east_asian":ea.get('typeface') if ea is not None else None,
                              "color":xml_color(rp)})
            for pic in root.findall(".//p:pic",NS):
                xf=pic.find("p:spPr/a:xfrm",NS)
                nv=pic.find('p:nvPicPr/p:cNvPr',NS)
                name=nv.get('name','') if nv is not None else ''
                # Exported pseudo textures are decoration, not missing/extra
                # content images. Keep them visible in the inventory/report.
                decorative=bool(re.search(r'(^|[\s_-])(pseudo[-_ ]?texture|bg[-_ ]?texture|background[-_ ]?texture)([\s_-]|$)',name,re.I))
                if xf is not None:item["images"].append({**geom(xf),'source':name,'decorative':decorative})
            relpart=posixpath.join(posixpath.dirname(part),"_rels",posixpath.basename(part)+".rels")
            if relpart in z.namelist():
                for rel in ET.fromstring(z.read(relpart)):
                    if rel.get("Type","").endswith("/notesSlide"):
                        npart=resolve_target(part,rel.get("Target")); nr=ET.fromstring(z.read(npart))
                        bodies=[s for s in nr.findall(".//p:sp",NS) if s.find("p:nvSpPr/p:nvPr/p:ph[@type='body']",NS) is not None]
                        item["notes"]="\n".join("".join(t.text or "" for t in s.findall(".//a:t",NS)) for s in bodies)
            pages.append(item)
        return pages,{"width_emu":sw,"height_emu":sh,"width_inches":sw/914400,"height_inches":sh/914400}


def color_close(a,b):
    return a["color"]==b["color"] and abs(a["alpha"]-b["alpha"])<=0.025


def line_distance(a,b):
    direct=max(abs(a[k]-b[k]) for k in ("x1","y1","x2","y2"))
    reverse=max(abs(a[k]-b[k2]) for k,k2 in (("x1","x2"),("x2","x1"),("y1","y2"),("y2","y1")))
    return min(direct,reverse)


def box_distance(a,b):
    return max(abs(a[k]-b[k]) for k in ("x","y","w","h"))


def compare_slide(dom,native,geometry_tolerance=1.75):
    errors=[]; warnings=list(dict.fromkeys(dom["warnings"]+native["warnings"]))
    def fail(kind,message,expected=None,actual=None):
        errors.append({"kind":kind,"message":message,"expected":expected,"actual":actual})
    if dom["background_image"]=="none" and dom["background"] and dom["background"]["alpha"]>=0.995:
        if not native["background"] or not color_close(dom["background"],native["background"]):
            fail("background","Slide background differs",dom["background"],native["background"])
    elif dom["background_image"]!="none":warnings.append("Slide image/gradient background requires visual review")
    for exp in dom["borders"]:
        candidates=sorted(native["borders"],key=lambda a:line_distance(exp,a))
        actual=next((a for a in candidates if color_close(exp,a) and line_distance(exp,a)<=geometry_tolerance and abs(exp["width"]-a["width"])<=0.4),None)
        if actual is None:
            fail("border","Missing or changed CSS border: "+exp["source"]+"/"+exp["side"],exp,candidates[0] if candidates else None)
        elif exp["style"] in ("dashed","dotted") and actual["style"]=="solid":
            fail("border-style","Dashed/dotted border became solid",exp,actual)
        elif exp["style"] not in ("solid","dashed","dotted"):
            warnings.append("Border style needs visual review: "+exp["style"])
    for exp in dom["rules"]:
        candidates=sorted(native["fills"],key=lambda a:box_distance(exp,a))
        actual=next((a for a in candidates if color_close(exp,a) and box_distance(exp,a)<=geometry_tolerance),None)
        if actual is None:
            fail("thin-rule","Missing or changed thin background rule: "+exp["source"],exp,candidates[0] if candidates else None)
            continue
        # A default outline can consume the entire fill of a 1px bar. It must
        # not be accepted merely because the rectangle and its fill exist.
        white=[a for a in native["borders"] if a["source"]==actual["source"] and a["color"]=="FFFFFF" and a["alpha"]>0.95]
        if white:fail("unwanted-rule-outline","Thin fill acquired a visible white outline",exp,white)
    for exp in dom["fills"]:
        if min(exp["w"],exp["h"])<=4:continue
        actual=next((a for a in native["fills"] if color_close(exp,a) and box_distance(exp,a)<=geometry_tolerance),None)
        if not actual:continue  # Equal ancestor fills may legitimately be omitted.
        for stroke in native["borders"]:
            if stroke["source"]!=actual["source"]:continue
            if not any(color_close(b,stroke) and line_distance(b,stroke)<=geometry_tolerance for b in dom["borders"]):
                fail("unexpected-outline","Fill acquired an outline absent from CSS: "+exp["source"],exp,stroke)
                break
    source_chars=Counter(significant(dom["text"])); target_chars=Counter(significant(native["text"]))
    missing=source_chars-target_chars; extra=target_chars-source_chars
    if missing:fail("text-missing","Visible text characters are missing",dict(missing),None)
    if extra:fail("text-extra","Unexpected or duplicated text characters",None,dict(extra))
    if normalized(dom["notes"])!=normalized(native["notes"]):
        fail("notes","Speaker notes differ",dom["notes"],native["notes"])
    content_images=[image for image in native['images'] if not image.get('decorative')]
    decorative_images=[image for image in native['images'] if image.get('decorative')]
    for exp in dom["images"]:
        if not exp["loaded"]:fail("source-image-unloaded","Source image did not load",exp,None);continue
        matches=[n for n in content_images if box_distance(exp,n)<=geometry_tolerance]
        if not matches:fail("image-geometry","Source image placement missing or changed",exp,content_images)
    if len(content_images)!=len(dom["images"]):
        warnings.append(f"Content image count DOM {len(dom['images'])}, PPTX {len(content_images)}; backgrounds/SVG may explain extras")
    if decorative_images:
        warnings.append(f"{len(decorative_images)} decorative texture image(s) excluded from content image count; appearance requires visual review")
    # Match unambiguous full text runs. Split/merged runs are reported for
    # review rather than assigned to the wrong occurrence by guesswork.
    style_checks=0
    for exp in dom["styles"]:
        key=normalized(exp["text"])
        if len(key)<2:continue
        candidates=[r for r in native["runs"] if normalized(r["text"])==key]
        if len(candidates)!=1:continue
        actual=candidates[0]; style_checks+=1
        expected_pt=exp["font_size"]*0.6
        if actual["font_size"] and abs(actual["font_size"]-expected_pt)>0.5:
            warnings.append(f"Font size review: {exp['source']} DOM {expected_pt:.2f}pt / PPTX {actual['font_size']:.2f}pt")
        expected_spacing=exp["letter_spacing"]*0.6
        if abs(expected_spacing-actual["letter_spacing"])>0.15:
            fail("letter-spacing","Character spacing differs: "+exp["source"],expected_spacing,actual["letter_spacing"])
        if (exp["font_weight"]>=600)!=actual["bold"]:
            fail("font-weight","Bold emphasis differs: "+exp["source"],exp["font_weight"],actual["bold"])
        if 400<exp["font_weight"]<600:
            warnings.append(f"Intermediate font weight requires visual review: {exp['source']} CSS {exp['font_weight']:g}; OOXML exposes regular/bold here")
        if exp["italic"]!=actual["italic"]:
            fail("font-italic","Italic emphasis differs: "+exp["source"],exp["italic"],actual["italic"])
        if exp["color"] and actual["color"] and not color_close(exp["color"],actual["color"]):
            fail("text-color","Text color differs: "+exp["source"],exp["color"],actual["color"])
        css_faces={face.strip().strip('\"\'').casefold() for face in exp['font_family'].split(',')}
        if actual['font_face'] and actual['font_face'].casefold() not in css_faces:
            warnings.append(f"Font family requires visual review: {exp['source']} CSS {exp['font_family']} / PPTX {actual['font_face']}")
        if actual["first_run"] and actual["text_align"] in ('l','left') and exp["text_align"] in ('start','left') and exp["direction"]!='rtl':
            native_left=actual['x']+actual['margin_left']
            if abs(native_left-exp['x'])>geometry_tolerance:
                punctuation=exp.get('leading_punctuation')
                if punctuation and punctuation['trim']>0.25:
                    warnings.append(f"Compressed leading CJK opening punctuation requires rendered review: {exp['source']} {punctuation['text']} Range width {punctuation['range_width']:.3f}px < Canvas advance {punctuation['nominal_advance']:.3f}px; native frame x {native_left:.3f} vs Range x {exp['x']:.3f} may compensate glyph trim. Han/Western script-start coordinates remain strict checks.")
                else:
                    fail('text-x-position','First text run starts at a different horizontal position: '+exp['source'],exp['x'],native_left)
    return {"number":native["number"],"id":dom["id"],"title":dom["title"],"status":"fail" if errors else "pass",
            "expected_borders":len(dom["borders"]),"expected_thin_rules":len(dom["rules"]),"matched_style_runs":style_checks,
            "content_images":{"dom":len(dom['images']),'pptx':len(content_images),'decorative_pptx':len(decorative_images)},
            "errors":errors,"review_warnings":list(dict.fromkeys(warnings))}


def collect(index,base_url,out_dir,pptx,timeout):
    from playwright.sync_api import sync_playwright
    relative=index.relative_to(ROOT).as_posix(); url=base_url.rstrip('/')+'/'+quote(relative,safe='/')+'?export=1'
    html_dir=out_dir/'html';html_dir.mkdir(parents=True,exist_ok=True)
    browser_errors=[]
    with sync_playwright() as p:
        browser=_platform.launch_chromium(p,headless=True)
        page=browser.new_context(viewport={"width":DESIGN_W,"height":DESIGN_H},accept_downloads=True,device_scale_factor=1).new_page()
        page.on('pageerror',lambda error:browser_errors.append(str(error)))
        page.goto(url,wait_until='load',timeout=30000)
        page.evaluate("() => document.fonts ? document.fonts.ready : null")
        page.evaluate("() => window.__deckHydrate && window.__deckHydrate(0,999)")
        page.evaluate("() => Promise.all([...document.images].map(i=>i.complete?1:new Promise(r=>{i.onload=i.onerror=r})))")
        page.wait_for_timeout(350)
        dom=page.evaluate(COLLECT_DOM)
        if pptx is None:
            pptx=out_dir/'export.pptx'
            with page.expect_download(timeout=timeout*1000) as download:
                page.evaluate("() => window.deckExportPptx({silentNotice:true}).catch(e => {throw e})")
            download.value.save_as(str(pptx))
        for no,item in enumerate(dom,1):
            page.evaluate("id => document.querySelectorAll('.slide').forEach(s=>s.style.display=s.id===id?'flex':'none')",item['id'])
            page.wait_for_timeout(50)
            page.locator('#'+item['id']).screenshot(path=str(html_dir/f'{no:02d}.png'))
        browser.close()
    return dom,pptx,browser_errors,url


def render_pptx(pptx,out_dir,timeout):
    soffice=_platform.find_soffice();pdftoppm=shutil.which('pdftoppm')
    if not soffice or not pdftoppm:
        return {"status":"unavailable","message":"LibreOffice and pdftoppm are required for optional visual comparison"}
    directory=out_dir/'pptx-render';directory.mkdir(exist_ok=True)
    env=dict(os.environ)
    if sys.platform=='darwin':
        cache=directory/'fontcache';cache.mkdir(exist_ok=True)
        config=directory/'fonts.conf'
        directories=['/System/Library/Fonts','/System/Library/AssetsV2/com_apple_MobileAsset_Font8','/Library/Fonts']
        config.write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'+''.join('<dir>'+escape(d)+'</dir>' for d in directories if Path(d).exists())+'<cachedir>'+escape(str(cache))+'</cachedir></fontconfig>',encoding='utf-8')
        env['FONTCONFIG_FILE']=str(config)
    # A fresh output location prevents an earlier PDF/PNG from being mistaken
    # for a successful new render when a destination directory is reused.
    with tempfile.TemporaryDirectory(prefix='deckstage-fidelity-lo-') as profile, tempfile.TemporaryDirectory(prefix='deckstage-fidelity-render-') as scratch:
        rendered=Path(scratch)
        command=[soffice,'-env:UserInstallation='+Path(profile).as_uri(),'--headless','--convert-to','pdf','--outdir',str(rendered),str(pptx)]
        r=subprocess.run(command,env=env,text=True,capture_output=True,timeout=timeout)
        (directory/'libreoffice.log').write_text(r.stdout+r.stderr,encoding='utf-8')
        pdf=rendered/(pptx.stem+'.pdf')
        if r.returncode or not pdf.exists():return {"status":"failed","message":r.stdout+r.stderr}
        r=subprocess.run([pdftoppm,'-scale-to-x',str(DESIGN_W),'-scale-to-y',str(DESIGN_H),'-png',str(pdf),str(rendered/'page')],text=True,capture_output=True,timeout=timeout)
        if r.returncode:return {"status":"failed","message":r.stdout+r.stderr}
        images=sorted(rendered.glob('page-*.png'),key=lambda p:int(re.search(r'-(\d+)\.png$',p.name).group(1)))
        for previous in list(directory.glob('page-*.png'))+list(directory.glob('[0-9][0-9].png')):previous.unlink()
        shutil.copyfile(pdf,directory/pdf.name)
        for i,path in enumerate(images,1):shutil.copyfile(path,directory/f'{i:02d}.png')
    return {"status":"rendered","renderer":"LibreOffice","images":len(images),'pdf':str(directory/(pptx.stem+'.pdf')),
      "note":"Rendering is a comparison aid, not proof of PowerPoint pixel identity"}


def read_pdf_baselines(pdf):
    """Read actual rendered font origins, not glyph bounding-box tops."""
    try:
        import pymupdf
    except ImportError:
        return None,{'status':'not-covered','reason':'PyMuPDF is not installed; rendered baseline validation was not performed'}
    pages=[]
    with pymupdf.open(pdf) as document:
        for page in document:
            runs=[]
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines',[]):
                    for span in line.get('spans',[]):
                        if not normalized(span.get('text','')):continue
                        runs.append({'text':span['text'],'x':span['origin'][0]/page.rect.width*DESIGN_W,
                          'baseline_y':span['origin'][1]/page.rect.height*DESIGN_H,'font':span.get('font'),
                          'font_size':span.get('size'),'origin_points':list(span['origin'])})
            pages.append(runs)
    return pages,{'status':'covered','renderer':'LibreOffice','measurement':'PyMuPDF span.origin, normalized to the 1600×900 design canvas',
      'boundary':'This profile checks LibreOffice rendering; it does not establish Microsoft PowerPoint baselines'}


def compare_baselines(dom,pdf_runs,tolerance):
    """Conservatively pair unique, single-line DOM nodes and PDF text spans."""
    dom_counts=Counter(normalized(style['text']) for style in dom['styles'])
    pdf_counts=Counter(normalized(run['text']) for run in pdf_runs)
    by_text={normalized(run['text']):run for run in pdf_runs}
    skipped=Counter();checked=[];errors=[]
    for style in dom['styles']:
        key=normalized(style['text']);baseline=style.get('baseline')
        if not baseline or not isinstance(baseline.get('y'),(int,float)):
            skipped['DOM baseline unavailable']+=1;continue
        if baseline.get('lines')!=1:
            skipped['multiline DOM text requires visual review']+=1;continue
        if baseline.get('marker_status')!='verified':
            skipped['DOM baseline marker '+baseline.get('marker_status','unavailable')]+=1;continue
        if dom_counts[key]!=1:
            skipped['repeated DOM text is ambiguous']+=1;continue
        if pdf_counts[key]!=1:
            skipped['no unique complete PDF span (split, merged or repeated text)']+=1;continue
        run=by_text[key];delta=run['baseline_y']-baseline['y']
        match={'source':style['source'],'text':style['text'],'dom_baseline_y':baseline['y'],
          'dom_marker_y':baseline['marker_y'],'pdf_baseline_y':run['baseline_y'],'delta':delta,'pdf_font':run['font']}
        checked.append(match)
        if abs(delta)>tolerance:
            errors.append({'kind':'rendered-baseline','message':f"LibreOffice font baseline differs: {style['source']} {style['text'].strip()[:50]} ({delta:+.2f} design px)",
              'expected':{'baseline_y':baseline['y'],'marker_y':baseline['marker_y']},
              'actual':{'baseline_y':run['baseline_y'],'font':run['font'],'delta':delta}})
    return {'status':'fail' if errors else ('pass' if checked else 'not-covered'),'checked':len(checked),
      'failed':len(errors),'skipped':dict(skipped),'matches':checked},errors


def read_pdf_characters(pdf):
    import pymupdf
    pages=[]
    with pymupdf.open(pdf) as document:
        for page in document:
            characters=[]
            for block in page.get_text('rawdict')['blocks']:
                for line in block.get('lines',[]):
                    for span in line.get('spans',[]):
                        for character in span.get('chars',[]):
                            if not normalized(character.get('c','')):continue
                            characters.append({'text':character['c'],'x':character['origin'][0]/page.rect.width*DESIGN_W,
                              'baseline_y':character['origin'][1]/page.rect.height*DESIGN_H,'font':span.get('font')})
            pages.append(characters)
    return pages


def compare_character_positions(dom,pdf_characters,tolerance):
    """Match reciprocal nearest equal characters, independent of export runs.

    All matchable characters describe the error distribution. Only the first
    Han/Western character of each script segment is a hard acceptance
    check; within-word kerning and ligatures remain a renderer review boundary.
    """
    source=dom.get('characters',[]);by_character={};candidates={};reverse={};skipped=Counter()
    for i,character in enumerate(pdf_characters):
        key=normalized(character['text'])
        if len(key)==1:by_character.setdefault(key,[]).append((i,character))
    for i,character in enumerate(source):
        key=normalized(character['text'])
        if len(key)!=1:
            skipped['non-single-character normalization/ligature']+=1;continue
        nearby=[]
        for j,rendered in by_character.get(key,[]):
            dx=rendered['x']-character['x'];dy=rendered['baseline_y']-character['baseline_y']
            # Search is intentionally wider than the acceptance threshold so
            # a real 1/4-em spacing defect is matched and failed, not skipped.
            if abs(dx)>max(64,character['font_size']*3) or abs(dy)>max(12,character['font_size']*.5):continue
            distance=(dx*dx+dy*dy)**.5
            nearby.append((distance,j))
            reverse.setdefault(j,[]).append((distance,i))
        candidates[i]=sorted(nearby)
    for values in reverse.values():values.sort()
    matches=[];errors=[];starts=0
    for i,character in enumerate(source):
        values=candidates.get(i,[])
        if not values:
            skipped['no nearby matching rendered character']+=1;continue
        distance,j=values[0]
        if len(values)>1 and values[1][0]-distance<=tolerance:
            skipped['ambiguous nearest rendered character']+=1;continue
        back=reverse[j]
        if back[0][1]!=i or (len(back)>1 and back[1][0]-back[0][0]<=tolerance):
            skipped['non-unique reciprocal nearest character']+=1;continue
        if not character['baseline_verified']:
            skipped['DOM character baseline marker unverified']+=1;continue
        rendered=pdf_characters[j];dx=rendered['x']-character['x'];dy=rendered['baseline_y']-character['baseline_y']
        match={'source':character['source'],'text_node':character['text_node'],'char_index':character['char_index'],
          'text':character['text'],'script_start':character['script_start'],'dom_x':character['x'],'pdf_x':rendered['x'],
          'dom_baseline_y':character['baseline_y'],'pdf_baseline_y':rendered['baseline_y'],'delta_x':dx,'delta_y':dy,'pdf_font':rendered['font']}
        matches.append(match)
        if character['script_start']:
            starts+=1
            if max(abs(dx),abs(dy))>tolerance:
                errors.append({'kind':'rendered-script-start','message':f"LibreOffice script segment origin differs: {character['source']} char {character['char_index']} {character['text']} (x {dx:+.2f}, baseline {dy:+.2f} design px)",
                  'expected':{'x':character['x'],'baseline_y':character['baseline_y']},
                  'actual':{'x':rendered['x'],'baseline_y':rendered['baseline_y'],'delta_x':dx,'delta_y':dy,'font':rendered['font']}})
    absolute_x=sorted(abs(m['delta_x']) for m in matches)
    return {'status':'fail' if errors else 'pass' if starts else 'not-covered','characters_checked':len(matches),
      'script_starts_checked':starts,'failed':len(errors),'skipped':dict(skipped),
      'max_abs_x':max(absolute_x,default=None),'p95_abs_x':absolute_x[min(len(absolute_x)-1,int(len(absolute_x)*.95))] if absolute_x else None,
      'max_abs_baseline':max((abs(m['delta_y']) for m in matches),default=None),'matches':matches},errors


def write_reports(out_dir,report):
    (out_dir/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# PPTX export fidelity audit','',f"Acceptance result: **{report['status'].upper()}**",f"DOM/OOXML structure: **{report['structural_status'].upper()}**",f"Rendered baseline profile: **{report['baseline_validation']['status'].upper()}**",f"Slides: {report['dom_slides']} DOM / {report['pptx_slides']} PPTX",f"Exported file: {report['pptx']}",'','The browser DOM and actual OOXML are compared independently of the exporter model. Structural PASS is not a visual sign-off. The machine-readable expected/actual evidence is in report.json; raw inventories are in dom.json, pptx-structure.json and (when rendered) pdf-baselines.json.','','## Machine-readable findings','']
    for issue in report['errors']:lines.append('- '+issue['kind']+': '+issue['message'])
    for page in report['slides']:
        images=page['content_images']
        lines.extend([f"### {page['number']:02d} {page['title']}",'',f"{page['status'].upper()} (DOM/OOXML {page['structural_status']}); {page['expected_borders']} CSS borders; {page['expected_thin_rules']} thin rules; {page['matched_style_runs']} unambiguous text-style checks; content images {images['dom']} DOM / {images['pptx']} PPTX; decorative images {images['decorative_pptx']}."])
        baseline=page.get('baseline_validation')
        if baseline:
            lines.append(f"Rendered baseline check: {baseline['status']}; {baseline.get('checked',0)} unique single-line text spans checked; {baseline.get('failed',0)} mismatches.")
            for reason,count in baseline.get('skipped',{}).items():lines.append(f"- Baseline review: {count} skipped — {reason}.")
        characters=page.get('character_validation')
        if characters:
            lines.append(f"Rendered script origins: {characters['status']}; {characters['characters_checked']} reciprocal-nearest characters measured; {characters['script_starts_checked']} script starts checked; {characters['failed']} mismatches. Character x errors: max {characters['max_abs_x']}, p95 {characters['p95_abs_x']} design px.")
            for reason,count in characters['skipped'].items():lines.append(f"- Character review: {count} skipped — {reason}.")
        for error in page['errors']:lines.append('- **'+error['kind']+'**: '+error['message'])
        for warning in page['review_warnings']:lines.append('- Review: '+warning)
        lines.append('')
    lines.extend(['## Visual review boundary','','Open comparison.html and inspect each page at presentation size:','',
      '- Divider continuity, thin-rule contrast, opacity, rounded corners and decorative paper texture.',
      '- Heading and body wrapping, line spacing, typeface fallback, mixed Chinese/Latin baseline, character spacing and alignment.',
      '- Image fit, crop, sharpness, captions and overlap with neighboring elements.',
      '- Final page count/order, edge clipping and speaker notes in the presentation application.','',
      'A successful structural check does not certify identical font rasterization. LibreOffice is an independent renderer, not Microsoft PowerPoint. Its baseline check uses actual PDF font origins against DOM Range + Canvas font ascent, cross-checked by zero-height inline baseline markers. Complete spans require unique, single-line matches. An additional raw-PDF-character check matches same-character reciprocal spatial neighbors and verifies first Han/Western script origins independently of export text boxes; Western includes ASCII nonwhitespace punctuation and U+2010–2015 dashes. Other character positions describe the error distribution. Ambiguous matches, ligatures and unverified DOM baselines require visual review. Complex pseudo-elements, gradients, SVG, grouped transforms and image pixel content remain visual review items.','',json.dumps(report['render'],ensure_ascii=False),'',json.dumps(report['baseline_validation'],ensure_ascii=False),'',json.dumps(report['character_validation'],ensure_ascii=False)])
    (out_dir/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    body=[]
    for page in report['slides']:
        no=page['number']; actual=out_dir/'pptx-render'/f'{no:02d}.png'
        body.append('<section><h2>'+escape(f"{no:02d} {page['title']} — {page['status']}")+'</h2><div class="pair"><figure><figcaption>Browser</figcaption><img src="html/'+f'{no:02d}.png'+'"></figure><figure><figcaption>PPTX rendered by LibreOffice</figcaption>'+('<img src="pptx-render/'+f'{no:02d}.png'+'">' if actual.exists() else '<p>Not rendered. Run with --render-pptx.</p>')+'</figure></div></section>')
    html='<!doctype html><meta charset="utf-8"><title>PPTX fidelity comparison</title><style>body{font:16px system-ui;margin:24px;background:#f2f2f2;color:#15221c}h1{font-size:28px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:16px}figure{margin:0}img{width:100%;display:block;background:white}figcaption{margin:8px 0}section{margin-bottom:32px}@media(max-width:900px){.pair{grid-template-columns:1fr}}</style><h1>PPTX fidelity comparison</h1><p>Acceptance '+escape(report['status'])+'; DOM/OOXML structure '+escape(report['structural_status'])+'; LibreOffice baseline profile '+escape(report['baseline_validation']['status'])+'. Font rasterization, crop and other alignment require visual review.</p>'+''.join(body)
    (out_dir/'comparison.html').write_text(html,encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--index',required=True,help='Deck entry below repository root')
    parser.add_argument('--pptx',type=Path,help='Audit an existing PPTX; omitted means actual browser export')
    parser.add_argument('--out-dir',type=Path,help='Report and screenshots directory')
    parser.add_argument('--base-url',default='http://127.0.0.1:8899')
    parser.add_argument('--render-pptx',action='store_true',help='Render through LibreOffice, validate PDF font baselines, and make a side-by-side review gallery')
    parser.add_argument('--timeout',type=int,default=240)
    parser.add_argument('--geometry-tolerance',type=float,default=1.75,help='Maximum design-pixel coordinate/extent discrepancy')
    parser.add_argument('--warn-only',action='store_true',help='Still report structural failures, but exit 0')
    args=parser.parse_args()
    index=(ROOT/args.index).resolve()
    if not index.is_relative_to(ROOT) or not index.exists():parser.error('--index must identify an existing deck below repository root')
    out=(args.out_dir or ROOT/'exports/fidelity'/datetime.now().strftime('%Y%m%d-%H%M%S')).resolve();out.mkdir(parents=True,exist_ok=True)
    pptx=args.pptx.resolve() if args.pptx else None
    if pptx and not pptx.exists():parser.error('--pptx does not exist')
    dom,pptx,browser_errors,url=collect(index,args.base_url,out,pptx,args.timeout)
    native,size=read_pptx(pptx)
    errors=[]
    if len(dom)!=len(native):errors.append({'kind':'page-count','message':f'DOM {len(dom)} / PPTX {len(native)}'})
    for e in browser_errors:errors.append({'kind':'browser-error','message':e})
    pages=[compare_slide(d,n,args.geometry_tolerance) for d,n in zip(dom,native)]
    structural_count=len(errors)+sum(len(p['errors']) for p in pages)
    for page in pages:page['structural_status']=page['status']
    render=render_pptx(pptx,out,args.timeout) if args.render_pptx else {'status':'not-requested'}
    if args.render_pptx and render['status']!='rendered':errors.append({'kind':'render-unavailable','message':render.get('message','Render failed')})
    if render.get('status')=='rendered' and render.get('images')!=len(native):errors.append({'kind':'render-page-count','message':f"Rendered {render.get('images')} / PPTX {len(native)}"})
    baseline_validation={'status':'not-requested','reason':'Run with --render-pptx to check actual LibreOffice font baselines'}
    character_validation={'status':'not-requested','reason':'Run with --render-pptx to check actual PDF script-segment origins'}
    if render.get('status')=='rendered':
        pdf_pages,baseline_validation=read_pdf_baselines(render['pdf'])
        if pdf_pages is not None:
            (out/'pdf-baselines.json').write_text(json.dumps(pdf_pages,ensure_ascii=False,indent=2),encoding='utf-8')
            for dom_page,pdf_runs,page in zip(dom,pdf_pages,pages):
                page['baseline_validation'],differences=compare_baselines(dom_page,pdf_runs,args.geometry_tolerance)
                page['errors'].extend(differences)
                if differences:page['status']='fail'
            baseline_validation['checked']=sum(p.get('baseline_validation',{}).get('checked',0) for p in pages)
            baseline_validation['failed']=sum(p.get('baseline_validation',{}).get('failed',0) for p in pages)
            baseline_validation['dom_text_nodes']=sum(len(p['styles']) for p in dom)
            baseline_validation['dom_markers_verified']=sum(s.get('baseline',{}).get('marker_status')=='verified' for p in dom for s in p['styles'])
            baseline_validation['skipped']=sum(sum(p.get('baseline_validation',{}).get('skipped',{}).values()) for p in pages)
            baseline_validation['tolerance_design_px']=args.geometry_tolerance
            baseline_validation['status']='fail' if baseline_validation['failed'] else ('pass' if baseline_validation['checked'] else 'not-covered')
            pdf_characters=read_pdf_characters(render['pdf'])
            (out/'pdf-characters.json').write_text(json.dumps(pdf_characters,ensure_ascii=False,indent=2),encoding='utf-8')
            for dom_page,characters,page in zip(dom,pdf_characters,pages):
                page['character_validation'],differences=compare_character_positions(dom_page,characters,args.geometry_tolerance)
                page['errors'].extend(differences)
                if differences:page['status']='fail'
            character_validation={'status':'fail' if any(p['character_validation']['failed'] for p in pages) else 'pass' if any(p['character_validation']['script_starts_checked'] for p in pages) else 'not-covered',
              'renderer':'LibreOffice','measurement':'PyMuPDF rawdict char.origin against DOM per-character Range, with reciprocal nearest equal-character matching',
              'characters_checked':sum(p['character_validation']['characters_checked'] for p in pages),
              'script_starts_checked':sum(p['character_validation']['script_starts_checked'] for p in pages),
              'failed':sum(p['character_validation']['failed'] for p in pages),'tolerance_design_px':args.geometry_tolerance,
              'boundary':'Hard checks cover first Han/Western script characters, including ASCII punctuation and U+2010–2015 dashes; other character positions are distribution evidence. Ambiguous matches and unverified DOM baselines are skipped.'}
        else:character_validation={'status':'not-covered','reason':baseline_validation['reason']}
    count=len(errors)+sum(len(p['errors']) for p in pages)
    incomplete=args.render_pptx and baseline_validation['status']=='not-covered' and character_validation['status']=='not-covered'
    report={'status':'fail' if count else 'incomplete' if incomplete else 'pass','structural_status':'fail' if structural_count else 'pass',
      'generated_at':datetime.now(timezone.utc).isoformat(),'source_url':url,'pptx':str(pptx),'slide_size':size,
      'dom_slides':len(dom),'pptx_slides':len(native),'errors':errors,'slides':pages,'render':render,'baseline_validation':baseline_validation,'character_validation':character_validation,'visual_review':'required',
      'limits':['Simple CSS solid/dashed/dotted borders and thin solid background rules are matched structurally.',
        'Simple pseudo background rules are checked; complex pseudo/gradient/SVG appearance requires visual review.',
        'Only unambiguous complete text runs are compared for color/emphasis/spacing; font metrics and line wrapping require side-by-side review.',
        'Rendered baselines use LibreOffice PDF span origins only for uniquely matched single-line text with verified DOM baseline markers; this does not establish PowerPoint baseline identity.',
        'Raw PDF character origins are compared to DOM character Ranges using reciprocal nearest equal-character matching; script-segment starts are hard checks, ambiguous matches are skipped.',
        'When a leading CJK opening punctuation Range is narrower than its Canvas nominal advance, a shifted native frame can compensate glyph trim; the frame-x difference is a review warning, while Han/Western script origins remain strict.',
        'Source text coverage uses normalized character counts, not semantic equivalence.',
        'Content images are checked for load/placement/count; crop, encoded pixel content and rendering sharpness require visual review.',
        'Explicitly named pseudo-texture/bg-texture/background-texture images are inventoried as decoration and excluded from content image counts.']}
    (out/'dom.json').write_text(json.dumps(dom,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'pptx-structure.json').write_text(json.dumps(native,ensure_ascii=False,indent=2),encoding='utf-8')
    write_reports(out,report)
    print(f"export_fidelity_audit: {len(native)} slides, {structural_count} structural findings, {count-structural_count} render/baseline findings, {sum(len(p['review_warnings']) for p in pages)} review warnings")
    print('Rendered baseline validation:',json.dumps(baseline_validation,ensure_ascii=False))
    print('Rendered script-origin validation:',json.dumps(character_validation,ensure_ascii=False))
    for page in pages:
        if page['errors']:print(f"  FAIL {page['number']:02d} {page['title']}: "+', '.join(sorted({e['kind'] for e in page['errors']})))
        else:print(f"  PASS {page['number']:02d} {page['title']}")
    print('Reports:',out/'report.md')
    print('Visual review:',out/'comparison.html')
    raise SystemExit(0 if args.warn_only else 1 if count else 2 if incomplete else 0)


if __name__=='__main__':
    main()
