/** Generate editable, non-illustrated workflow assets; no analysis tools run. */
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const out=path.join(root,'docs','assets');
const stem='metavirome-workflow-vector',W=2560,H=1640;
const ink='#18344C',muted='#587085',line='#667F93';
const palette={input:['#EAF4FF','#3A8BCE'],core:['#FFF6E7','#C68C34'],catalogue:['#E4F5ED','#218266'],community:['#EFF8F2','#42966B'],function:['#F4EFFB','#9371BB']};
const background=[],arrows=[],shapes=[],labels=[],cells=['<mxCell id="0"/><mxCell id="1" parent="0"/>'];
const nodes=new Map(),connections=[];
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/\n/g,'&#xa;');
const n=x=>Math.round(x*100)/100;
function cell(id,value,style,x,y,w,h,parent='1'){
  const owner=nodes.get(parent)||{x:0,y:0};
  cells.push(`<mxCell id="${id}" value="${esc(value)}" style="${style}" vertex="1" parent="${parent}"><mxGeometry x="${x-owner.x}" y="${y-owner.y}" width="${w}" height="${h}" as="geometry"/></mxCell>`);
}
function text(id,x,y,value,{size=22,color=ink,bold=false,anchor='start',owner=''}={}){
  labels.push(`<text id="${id}" x="${x}" y="${y}" font-size="${size}" fill="${color}" font-weight="${bold?700:400}" text-anchor="${anchor}"${owner?` data-owner="${owner}"`:''}>${esc(value)}</text>`);
  // Text is its own native draw.io cell, so font and wording remain editable.
  const width=owner?nodes.get(owner).w-24:value.length*size*.66+16;
  cell(id,value,`text;html=0;align=${anchor==='middle'?'center':'left'};verticalAlign=middle;strokeColor=none;fillColor=none;fontSize=${size};fontFamily=Arial;fontColor=${color};fontStyle=${bold?1:0};`,anchor==='middle'?x-width/2:x,y-size*.88,width,size*1.25,owner||'1');
}
function box(id,x,y,w,h,theme,rows,{dash=false}={}){
  const [fill,stroke]=palette[theme];
  nodes.set(id,{id,x,y,w,h,kind:'box'});
  shapes.push(`<rect id="${id}" data-kind="box" data-x="${x}" data-y="${y}" data-width="${w}" data-height="${h}" x="${x}" y="${y}" width="${w}" height="${h}" rx="15" fill="${fill}" stroke="${stroke}" stroke-width="2"${dash?' stroke-dasharray="10 7"':''}/>`);
  cell(id,'',`rounded=1;arcSize=10;html=0;fillColor=${fill};strokeColor=${stroke};strokeWidth=2;${dash?'dashed=1;dashPattern=5 4;':''}`,x,y,w,h);
  for(const [i,row] of rows.entries()){
    const r=typeof row==='string'?{value:row,dy:38+i*34}:row;
    text(id+'_label_'+i,x+w/2,y+r.dy,r.value,{size:r.size||22,color:r.color||ink,bold:r.bold||false,anchor:'middle',owner:id});
  }
  return nodes.get(id);
}
function side(node,s,f=.5){return s==='top'?{x:node.x+node.w*f,y:node.y}:s==='bottom'?{x:node.x+node.w*f,y:node.y+node.h}:s==='left'?{x:node.x,y:node.y+node.h*f}:{x:node.x+node.w,y:node.y+node.h*f};}
function edge(id,source,target,{from='bottom',to='top',sf=.5,tf=.5,via=[],dash=false,color=line,width=2.4}={}){
  const a=nodes.get(source),b=nodes.get(target),start=side(a,from,sf),end=side(b,to,tf);
  const points=[start,...via,end];
  arrows.push(`<path id="${id}" data-edge="true" data-source="${source}" data-target="${target}" d="${points.map((p,i)=>`${i?'L':'M'}${n(p.x)} ${n(p.y)}`).join(' ')}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linejoin="round"${dash?' stroke-dasharray="9 7"':''} marker-end="url(#${color==='#218266'?'arrowGreen':'arrow'})"/>`);
  const port=(p,b,k)=>`${k}X=${Number(((p.x-b.x)/b.w).toFixed(6))};${k}Y=${Number(((p.y-b.y)/b.h).toFixed(6))};${k}Perimeter=0;`;
  cells.push(`<mxCell id="${id}" edge="1" parent="1" source="${source}" target="${target}" style="endArrow=block;endFill=1;html=0;rounded=0;strokeWidth=${width};strokeColor=${color};${dash?'dashed=1;dashPattern=5 4;':''}${port(start,a,'exit')}${port(end,b,'entry')}"><mxGeometry relative="1" as="geometry">${via.length?`<Array as="points">${via.map(p=>`<mxPoint x="${p.x}" y="${p.y}"/>`).join('')}</Array>`:''}</mxGeometry></mxCell>`);
  connections.push({id,source,target,optional:dash});
}
const row=(value,dy,size=22,bold=false,color=ink)=>({value,dy,size,bold,color});

background.push(`<rect width="${W}" height="${H}" fill="#FFFFFF"/>`);
text('title',60,67,'MetaVirome', {size:52,bold:true});
text('subtitle',60,110,'Analysis workflow | Non-illustrated, editable vector edition',{size:25,color:muted});
text('snapshot',2180,66,'LOCAL SOURCE SNAPSHOT · 2026-10-16',{size:19,color:muted,anchor:'middle'});

background.push('<rect x="60" y="150" width="2440" height="145" rx="18" fill="#F7FAFC" stroke="#BACCD9" stroke-dasharray="10 7"/>');
cell('qc_frame','', 'rounded=1;fillColor=#F7FAFC;strokeColor=#BACCD9;dashed=1;',60,150,2440,145);
text('qc_heading',85,184,'OPTIONAL STANDALONE PREPROCESSING · run qc_assembly',{size:22,bold:true,color:'#3976A0'});
box('raw_reads',100,207,330,56,'input',[row('Raw paired-end reads',36,23)]);
box('fastp',540,207,330,56,'input',[row('fastp · QC / trimming',36,23)]);
box('assembler',980,207,940,56,'input',[row('MEGAHIT (default) / metaSPAdes (optional)',36,23)]);
box('qc_contigs',2050,207,390,56,'input',[row('Assembled contigs',36,23)]);
for(const [a,b] of [['raw_reads','fastp'],['fastp','assembler'],['assembler','qc_contigs']])edge('qc_'+a,a,b,{from:'right',to:'left'});
text('qc_separate',2245,352,'Not automatically run by main-run',{size:20,color:muted,anchor:'middle'});

// Core cards follow execution order rather than output-folder numbering.
text('core_heading',60,380,'MAIN-RUN · VIRAL GENOME CATALOGUE CONSTRUCTION',{size:25,bold:true,color:'#9E6A1E'});
box('contigs',60,410,330,180,'input',[
  row('Assembled contigs',39,27,true),row('.fa / .fasta',78,23),row('Main-run entry',124,22),row('Use existing assemblies',157,20)
]);
edge('qc_to_contigs','qc_contigs','contigs',{dash:true,to:'left',via:[{x:2245,y:328},{x:35,y:328},{x:35,y:500}]});
box('discovery',460,410,450,180,'core',[
  row('01  Virus identification',35,27,true),row('run virus-identification',66,18,false,muted),row('VIBRANT · VirSorter2 · geNomad',103,22),row('Default: support from ≥2 of 3 tools',136,21),row('Length filter: 5000 bp default',165,21)
]);
box('curation',980,410,350,180,'core',[
  row('02a  Quality curation',35,26,true),row('votus-cluster: curation',66,18,false,muted),row('CheckV + evidence filtering',106,21),row('Curated viral contigs',143,23,true),row('Retain whole contigs by default',168,18)
]);
box('binning',1400,410,520,180,'core',[
  row('06  Viral genome binning',35,27,true),row('run virus-binning · contigs mode',66,18,false,muted),row('Bowtie2 + samtools → vRhyme',104,24),row('Input: curated contigs + paired reads',136,21),row('Output: vMAGs + unbinned viruses',165,21,true)
]);
box('clustering',1990,410,510,180,'core',[
  row('02b  Final clustering & QC',35,27,true),row('votus-cluster: finalization',66,18,false,muted),row('MMseqs2 → representative CheckV',105,23),row('95% identity / 85% coverage',141,23),row('Final species-level representatives',168,20)
]);
for(const [a,b] of [['contigs','discovery'],['discovery','curation'],['curation','binning'],['binning','clustering']])edge('core_'+a,a,b,{from:'right',to:'left',width:3});
box('paired_reads',60,630,330,65,'input',[row('Paired-end reads',40,25,true)]);
edge('reads_for_contig_mapping','paired_reads','binning',{from:'right',to:'bottom',via:[{x:1660,y:662.5}],width:2});
text('contig_mapping_note',510,646,'Contig-aligned BAMs are generated for binning',{size:21,color:muted});
text('reads_note',60,726,'The same paired reads are also inputs to final-vOTU mapping below.',{size:21,color:muted});
box('votus',60,760,2440,80,'catalogue',[
  row('vOTUs.fasta  |  Shared input for all downstream modules',35,30,true,'#166D56'),row('02_votus_cluster · Final representative sequences + CheckV quality reports',65,21,false,'#166D56')
]);
edge('publish_catalogue','clustering','votus',{via:[{x:2245,y:713},{x:1280,y:713}],width:3,color:'#218266'});

text('community_heading',365,897,'TAXONOMY, LIFESTYLE & COMMUNITY PROFILING',{size:23,bold:true,color:'#2A7650'});
box('taxonomy',60,935,550,220,'community',[
  row('03  Taxonomic classification',37,27,true),row('run votus-tax-classification',69,18,false,muted),row('geNomad · DIAMOND · HMMER · vConTACT3',109,21),row('Integrated evidence (default)',143,23),row('geNomad-only mode (optional)',177,21),row('Output: vOTU taxonomy',205,21,true)
]);
box('lifestyle',690,935,550,220,'community',[
  row('04  Lifestyle prediction',37,27,true),row('run votus-lifestyle-prediction',69,18,false,muted),row('DeePhage (default)',112,25),row('PhaBOX2 / PhaTYP (optional)',150,22),row('Output: lifestyle annotations',201,22,true)
]);
box('mapping',1320,935,550,220,'community',[
  row('05  Mapping & abundance',37,27,true),row('run votus-mapping',69,18,false,muted),row('Inputs: final vOTUs + paired-end reads',108,22),row('Bowtie2 · samtools · CoverM',146,24),row('Sorted BAM + index · RPKM / TPM',199,23,true)
]);
box('diversity',1950,935,550,220,'community',[
  row('07  Population diversity',37,27,true),row('run votus-diversity',69,18,false,muted),row('MetaPop',111,26),row('Final vOTUs + reused vOTU-aligned BAMs',150,21),row('Microdiversity & macrodiversity',199,23,true)
]);
for(const id of ['taxonomy','lifestyle','mapping','diversity']){
  const b=nodes.get(id);edge('fasta_'+id,'votus',id,{sf:(b.x+b.w/2-60)/2440});
}
edge('mapping_bam_reuse','mapping','diversity',{from:'right',to:'left',color:'#218266',width:3});
text('bam_label',1910,1028,'BAMs',{size:18,bold:true,color:'#218266',anchor:'middle'});

text('function_heading',1320,1230,'FUNCTION, HOST ASSOCIATIONS & ANTI-DEFENSE',{size:23,bold:true,color:'#75529B'});
box('amg',60,1270,740,250,'function',[
  row('08  Auxiliary metabolic genes',37,28,true),row('run votus-AMG',69,19,false,muted),row('Final vOTUs → VirSorter2 --prep-for-dramv',113,24),row('Matched FASTA + affi → DRAM-v',153,25),row('Annotate / distill',190,22),row('Output: candidate AMGs',230,24,true)
]);
box('host',910,1270,740,250,'function',[
  row('09  Virus–host prediction',37,28,true),row('run votus-host-prediction',69,19,false,muted),row('iPHoP (default) / PhaBOX2 (optional)',110,24),row('Output: predicted virus–host links',147,23,true),row('Optional MAGs: GTDB-Tk → iPHoP add_to_db',193,22),row('Custom reference database → host prediction',228,22)
]);
box('antidefense',1760,1270,740,250,'function',[
  row('10  Anti-defense systems',37,28,true),row('run votus-anti-defense',69,19,false,muted),row('AntiDefenseFinder',115,27),row('Environment: Virome-AntiDefenseFinder',156,22),row('Output: systems, genes & HMM evidence',215,24,true)
]);
edge('fasta_amg','votus','amg',{from:'left',to:'top',via:[{x:25,y:800},{x:25,y:1185},{x:430,y:1185}]});
edge('fasta_host','votus','host',{sf:(1278-60)/2440,via:[{x:1278,y:1200},{x:1280,y:1200}]});
edge('fasta_antidefense','votus','antidefense',{from:'right',via:[{x:2530,y:800},{x:2530,y:1200},{x:2130,y:1200}]});

text('reading_note',60,1570,'Arrows show data dependencies, not parallel execution. main-run executes modules sequentially.',{size:24,bold:true});
text('numbering_note',60,1610,'Numbers match output folders, not execution order. Dashed link: optional preprocessing. MAG enhancement is optional.',{size:21,color:muted});

// Both formats share the same semantic nodes, text and connection endpoints.
const defs=`<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 9 5 0 9Z" fill="${line}"/></marker><marker id="arrowGreen" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 9 5 0 9Z" fill="#218266"/></marker></defs>`;
const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="title_text desc"><title id="title_text">MetaVirome editable vector workflow</title><desc id="desc">A non-illustrated dependency map of optional preprocessing, viral catalogue reconstruction, and seven downstream analyses. Contig mapping precedes binning; final-vOTU BAMs are reused by MetaPop.</desc>${defs}<g font-family="Arial,Helvetica,sans-serif">${background.join('')}${arrows.join('')}${shapes.join('')}${labels.join('')}</g></svg>`;
const drawio=`<mxfile host="app.diagrams.net" agent="MetaVirome"><diagram id="metavirome-vector" name="Editable workflow"><mxGraphModel dx="${W}" dy="${H}" grid="0" guides="1" tooltips="1" connect="1" arrows="1" page="1" pageScale="1" pageWidth="${W}" pageHeight="${H}" background="#FFFFFF"><root>${cells.join('')}</root></mxGraphModel></diagram></mxfile>`;
const html=`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MetaVirome | Editable vector workflow</title><style>*{box-sizing:border-box}body{margin:0;background:#EDF3F7;color:${ink};font:16px/1.5 Arial,sans-serif}header{padding:22px 30px;display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap;background:white}h1{font-size:23px;margin:0}nav{display:flex;gap:12px}a{color:#286B89}main{padding:24px;overflow:auto}svg{display:block;width:100%;height:auto;background:white;box-shadow:0 4px 24px #193E5315}footer{padding:0 30px 24px;color:${muted}}button{font:inherit;padding:7px 13px;border:1px solid #B5CCDB;border-radius:6px;background:#F3F8FB;color:${ink};cursor:pointer}body.full svg{width:${W}px;max-width:none}</style></head><body><header><h1>MetaVirome | Non-illustrated vector workflow</h1><nav><button id="zoom" type="button" aria-pressed="false">View full size</button><a href="${stem}.svg" download>SVG</a><a href="${stem}.drawio" download>Editable draw.io</a><a href="${stem}.png" download>PNG</a></nav></header><main>${svg}</main><footer>Local source snapshot: 2026-10-16. Native editable shapes and text; no embedded raster image. Diagram shows software relationships, not a completed biological analysis.</footer><script>document.getElementById('zoom').onclick=function(){const full=document.body.classList.toggle('full');this.textContent=full?'Fit to window':'View full size';this.setAttribute('aria-pressed',String(full));};</script></body></html>`;
for(const ext of ['svg','drawio','html','scene.json'])if(fs.existsSync(path.join(out,stem+'.'+ext)))throw new Error('Preserve existing vector assets before regenerating.');
for(const [ext,data] of [['svg',svg],['drawio',drawio],['html',html],['scene.json',JSON.stringify({width:W,height:H,nodes:[...nodes.values()],connections},null,2)]]){
  const target=path.join(out,stem+'.'+ext);fs.writeFileSync(target,data,{flag:'wx'});console.log(target);
}
