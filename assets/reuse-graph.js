/* Draw only the cited, currently visible records. Layout uses local D3. */
function reuseGraph(form, groups) {
  const box = document.getElementById('network');
  const panel = box.querySelector('.graph-proof');
  const status = box.querySelector('.graph-stats');
  const svg = d3.select('#network svg');
  const tip=box.querySelector('.graph-tooltip');
  const expand=box.querySelector('.graph-expand');
  const canvas=box.querySelector('.graph-canvas');
  function enlarge(full){
    box.classList.toggle('expanded',full);
    document.documentElement.classList.toggle('network-open',full);
    expand.textContent=full?'Exit ⤡':'Expand ⤢';
    expand.setAttribute('aria-pressed',String(full));
    draw();
  }
  expand.onclick=()=>enlarge(!box.classList.contains('expanded'));
  document.addEventListener('keydown',e=>{if(e.key==='Escape' && box.classList.contains('expanded'))enlarge(false)});
  box.querySelector('a[href="#matches"]').onclick=()=>{if(box.classList.contains('expanded'))enlarge(false)};
  function tooltip(event,heading,detail) {
    tip.replaceChildren();
    const title=document.createElement('b');
    title.textContent=heading;
    tip.append(title,document.createTextNode(detail));
    tip.hidden=false;
    const rect=canvas.getBoundingClientRect();
    const x=event.clientX-rect.left, y=event.clientY-rect.top;
    tip.style.left=Math.max(6,Math.min(x+15,rect.width-tip.offsetWidth-7))+'px';
    tip.style.top=Math.max(5,y+tip.offsetHeight+18>rect.height?y-tip.offsetHeight-12:y+14)+'px';
  }
  const scene = svg.append('g');
  const fields = form.elements;
  const names = new Map([...fields.lab.options].map(o => [o.value, o.text]));
  const short = new Map([['ai2','AI2'],['common-crawl-foundation','Common Crawl'],
    ['technology-innovation-institute','TII'],['openbmb-modelbest','OpenBMB'],
    ['bsc-language-technologies-lab','BSC'],['swiss-ai-initiative','Swiss AI']]);
  let zoomLabels=()=>{};
  const zoom = d3.zoom().scaleExtent([0.6, 8])
    .filter(e => e.type === 'wheel' ? e.ctrlKey || e.metaKey : !e.button)
    .on('zoom', e => {scene.attr('transform', e.transform); zoomLabels(e.transform.k);});
  svg.call(zoom).on('dblclick.zoom', null);
  box.querySelector('[data-zoom="in"]').onclick = () => svg.call(zoom.scaleBy, 1.4);
  box.querySelector('[data-zoom="out"]').onclick = () => svg.call(zoom.scaleBy, 1/1.4);
  box.querySelector('[data-zoom="fit"]').onclick = () => svg.call(zoom.transform, d3.zoomIdentity);
  function focus(id) {
    fields.lab.value = id === fields.lab.value ? '' : id;
    fields.direction.value = '';
    fields.lab.dispatchEvent(new Event('input',{bubbles:true}));
  }
  box.querySelector('.graph-all').onclick = () => focus('');
  function show(edge) {
    panel.replaceChildren();
    const title = document.createElement('strong');
    title.textContent = names.get(edge.source.id) + ' → ' + names.get(edge.target.id);
    panel.append(title);
    for (const row of edge.rows) {
      const p = row.querySelector('p').cloneNode(true);
      p.prepend(row.closest('section').querySelector('h2').textContent + ' · ');
      panel.append(p);
    }
  }
  function draw() {
    tip.hidden=true;
    const links = new Map(), nodes = new Map();
    for (const group of groups) {
      if (group.hidden) continue;
      for (const row of group.querySelectorAll('li:not([hidden])')) {
        const a = group.dataset.from, b = row.dataset.to, key = a+'|'+b;
        if (!links.has(key)) {
          for (const id of [a,b]) {
            if (!nodes.has(id)) nodes.set(id,{id,neighbors:new Set()});
          }
          nodes.get(a).neighbors.add(b);
          nodes.get(b).neighbors.add(a);
          links.set(key,{source:nodes.get(a),target:nodes.get(b),rows:[]});
        }
        links.get(key).rows.push(row);
      }
    }
    const labs = [...nodes.values()].sort((a,b)=>b.neighbors.size-a.neighbors.size || a.id.localeCompare(b.id));
    const edges = [...links.values()];
    const current = fields.lab.value;
    box.hidden = !labs.length;
    zoomLabels=()=>{};
    scene.selectAll('*').remove();
    if (!labs.length) {
      if(box.classList.contains('expanded'))enlarge(false);
      return;
    }
    box.querySelector('.graph-all').hidden = !current;
    status.textContent = (current ? names.get(current)+'  ·  ' : '') + labs.length+' labs  /  '+edges.length+(edges.length===1?' link':' links');
    box.classList.toggle('overview',labs.length>50);
    for(const e of edges){
      e.type=e.rows.some(r=>['Model','Data','Tokenizer'].includes(r.dataset.kind))?'research':
        e.rows.some(r=>['Evaluation','Code'].includes(r.dataset.kind))?'tools':'support';
    }
    const width = svg.node().clientWidth, height = svg.node().clientHeight;
    const mobile = width < 600;
    svg.attr('viewBox',[0,0,width,height]).call(zoom.transform,d3.zoomIdentity);
    const scale = Math.min(1, Math.sqrt(width*height/labs.length)/59);
    for (const n of labs) {
      n.r = n.id===current ? 29 : labs.length<13 ? (mobile?16:21) : Math.min(29, 7+Math.sqrt(n.neighbors.size)*3.2)*scale;
      const name = short.get(n.id) || names.get(n.id);
      n.label = name.length>22 ? name.slice(0,20)+'…' : name;
    }
    // Keep dense neighborhoods readable by shortening long edges around high-degree labs.
    if (current) Object.assign(nodes.get(current), {fx:width/2,fy:height/2});
    const distance = Math.min(170,Math.max(58,Math.sqrt(width*height/labs.length)*1.3));
    const sim = d3.forceSimulation(labs).stop()
      .force('link',d3.forceLink(edges).distance(distance*.78).strength(.36))
      .force('repel',d3.forceManyBody().strength(-115*scale))
      .force('x',d3.forceX(width/2).strength(mobile?.085:.028))
      .force('y',d3.forceY(height/2).strength(mobile?.055:.10))
      .force('separate',d3.forceCollide(n=>n.r+9*scale).iterations(2));
    sim.tick(180);
    for (const [axis,size,pad] of [['x',width,mobile?27:50],['y',height,42]]) {
      const [lo,hi]=d3.extent(labs,n=>n[axis]);
      const factor=Math.min(labs.length<=4?2:5,(size-2*pad)/(hi-lo||1));
      for(const n of labs) n[axis]=size/2+(n[axis]-(hi+lo)/2)*factor;
    }
    // Spread crowded hubs while preserving the order of the force layout.
    if (labs.length > 40) {
      for (const [axis,size,pad] of [['x',width,mobile?17:40],['y',height,32]]) {
        const sorted=[...labs].sort((a,b)=>a[axis]-b[axis]);
        sorted.forEach((n,i)=>{
          const quantile=pad+(size-2*pad)*i/(sorted.length-1);
          n[axis]=n[axis]*.37+quantile*.63;
        });
      }
    }
    if(current && labs.length>12){
      const hub=nodes.get(current);
      hub.x=width/2; hub.y=height/2;
      const peers=labs.filter(n=>n!==hub);
      const rings=Math.ceil(peers.length/(mobile?12:24));
      peers.forEach((n,i)=>{
        const ring=i%rings, total=Math.ceil((peers.length-ring)/rings);
        const angle=2*Math.PI*(Math.floor(i/rings)+ring*.38)/total;
        const radius=Math.sqrt((ring+1)/rings);
        n.x=width/2+Math.cos(angle)*(width/2-(mobile?24:78))*radius;
        n.y=height/2+Math.sin(angle)*(height/2-45)*radius;
      });
    }
    // For small neighborhoods, arrange incoming and outgoing arrows on opposite sides.
    if(current && labs.length<=12){
      const hub=nodes.get(current);
      const before=labs.filter(n=>links.has(n.id+'|'+current));
      const after=labs.filter(n=>n!==hub&&!before.includes(n));
      const w=mobile?height:width, h=mobile?width:height;
      const place=(n,x,y)=>Object.assign(n,mobile?{x:y,y:x}:{x,y});
      const mid=before.length && after.length?.5:before.length?.72:.28;
      place(hub,w*mid,h/2);
      for(const side of [before,after])side.forEach((n,i)=>{
        const slots=mobile?3:6, cols=Math.ceil(side.length/slots);
        const col=Math.floor(i/slots), count=Math.min(slots,side.length-col*slots);
        const x=(col+1)/(cols+1)*.34;
        place(n,w*(side===before?x:1-x),h*(i%slots+.5)/count);
      });
    }
    // A final collision pass keeps labels and endpoints legible after fitting.
    for(const n of labs) {n.fx=n.fy=null;n.vx=n.vy=0;}
    const settle = d3.forceSimulation(labs).stop()
      .force('collision',d3.forceCollide(n=>n.r+(n.neighbors.size>=8 ? 24 : 6)*scale).iterations(3));
    for(let i=0;i<36;i++){
      settle.tick();
      for(const n of labs){
        const margin=n.r+6;
        n.x=Math.max(margin,Math.min(width-margin,n.x));
        n.y=Math.max(margin,Math.min(height-margin-13,n.y));
      }
    }
    function curve(e) {
      const a=e.source,b=e.target,dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||1;
      const bend=links.has(b.id+'|'+a.id) ? .29 : .08;
      const x=(a.x+b.x)/2-bend*dy,y=(a.y+b.y)/2+bend*dx;
      const end=(p,r)=>[p.x+r*(x-p.x)/Math.hypot(x-p.x,y-p.y),p.y+r*(y-p.y)/Math.hypot(x-p.x,y-p.y)];
      return 'M'+end(a,a.r+1)+' Q'+x+','+y+' '+end(b,b.r+3);
    }
    const defs=svg.select('defs');
    defs.selectAll('.arrow').remove();
    for(const [type,color] of [['research','#a56519'],['tools','#416588'],['support','#837b70']]){
      defs.append('marker').attr('class','arrow').attr('id','arrow-'+type)
        .attr('viewBox','0 0 8 8').attr('refX',7).attr('refY',4).attr('markerWidth',7)
        .attr('markerHeight',7).attr('orient','auto').append('path').attr('fill',color)
        .attr('d','M0,0 L8,4 L0,8 L2,4 Z');
    }
    const paths=scene.append('g').selectAll('g').data(edges).join('g').attr('class',e=>'network-link '+e.type);
    paths.append('path').attr('d',curve).attr('marker-end',e=>'url(#arrow-'+e.type+')');
    paths.append('path').attr('d',curve).attr('class','hit');

    const dots=scene.append('g').selectAll('g').data(labs).join('g').attr('class','network-node')
      .attr('transform',n=>'translate('+n.x+','+n.y+')').classed('chosen',n=>n.id===current);
    dots.filter(n=>n.neighbors.size>=6||n.id===current).append('circle').attr('class','halo').attr('r',n=>n.r+4);
    dots.attr('data-id',n=>n.id);
    dots.append('circle').attr('class','disc').attr('r',n=>n.r);
    dots.append('text').attr('class','monogram').attr('y',n=>n.r*.29).style('font-size',n=>n.r*.87+'px').text(n=>n.label[0]);
    // Keep transparent white logos readable on the Atlas paper background.
    dots.filter(n=>fields.lab.querySelector('option[value="'+n.id+'"]').dataset.logo==='1')
      .append('image').attr('href',n=>'/assets/logos/'+n.id+'.png')
      .attr('x',n=>-n.r*.72).attr('y',n=>-n.r*.72).attr('width',n=>n.r*1.44).attr('height',n=>n.r*1.44)
      .on('load',function(){
        const group=this.parentNode;
        group.querySelector('.monogram').style.display='none';
        const img=new Image();
        img.onload=()=>{
          const ctx=document.createElement('canvas').getContext('2d');
          ctx.drawImage(img,0,0,16,16);
          const pixels=ctx.getImageData(0,0,16,16).data;
          let contrast=0;
          for(let i=0;i<pixels.length;i+=4){
            contrast+=pixels[i+3]/255*(255-(pixels[i]+pixels[i+1]+pixels[i+2])/3);
          }
          if(contrast<2600)group.querySelector('.disc').style.fill='#514b42';
        };
        img.src=this.getAttribute('href');
      });
    // Place labels in a separate layer so another circle never clips a name.
    const occupied=[];
    const captionLayer=scene.append('g').attr('class','network-captions');

    const labels=captionLayer.selectAll('text').data(labs).join('text')
      .attr('class','node-name').text(n=>n.label);
    labels.each(function(n){
      const w=this.getComputedTextLength()+6;
      const gap=n.r+(n.neighbors.size>=6?7:4);
      const offsets=[[0,gap+8],[0,-gap-7],[gap+w/2,0],[-gap-w/2,0]];
      if(n.neighbors.size>=6){
        for(const side of [-1,1])for(const direction of [-1,1]){
          offsets.push([side*w*.32,direction*(gap+8)]);
        }
      }
      const clamp=x=>Math.min(width-w/2-2,Math.max(w/2+2,x));
      const possible=offsets.map(([dx,dy])=>{
        const x=clamp(n.x+dx),y=n.y+dy;
        const rect={left:x-w/2,right:x+w/2,top:y-8,bottom:y+8};
        const overlap=occupied.some(r=>rect.left<r.right && rect.right>r.left &&
          rect.top<r.bottom && rect.bottom>r.top);
        const collisions=labs.filter(m=>{
          const dx=Math.max(rect.left-m.x,m.x-rect.right,0);
          const dy=Math.max(rect.top-m.y,m.y-rect.bottom,0);
          return dx*dx+dy*dy<(m.r+1)**2;
        }).length;
        return {rect,x,y,cost:(overlap||rect.top<0||rect.bottom>height?100:0)+collisions};
      });
      const best=possible.sort((a,b)=>a.cost-b.cost)[0];
      n.hidden=best.cost>0 || (labs.length>75 && n.neighbors.size<(mobile?6:3));
      n.onZoom=!best.cost;
      if(n.onZoom) occupied.push(best.rect);
      d3.select(this).attr('x',best.x).attr('y',best.y+4).attr('opacity',n.hidden?0:1);
    });
    let large=false;
    zoomLabels=k=>{
      if(large===(k>=1.55))return;
      large=k>=1.55;
      highlight(selected);
    };
    let selected;
    function highlight(edge,node){
      paths.classed('active',e=>edge===e || node===e.source || node===e.target)
        .classed('faint',e=>!!(edge||node) && e!==edge && node!==e.source && node!==e.target);
      dots.classed('faint',n=>edge ? edge.source!==n && edge.target!==n : node && node!==n && !node.neighbors.has(n.id));
      labels.attr('opacity',n=>{
        if(edge && edge.source!==n && edge.target!==n)return 0;
        if(node && node!==n && !node.neighbors.has(n.id))return 0;
        return !n.hidden || (large && n.onZoom) || n===node || edge?.source===n || edge?.target===n ? 1:0;
      });
    }

    paths.on('mousemove',(event,e)=>tooltip(event,names.get(e.source.id)+' → '+names.get(e.target.id),e.rows.map(r=>r.closest('section').querySelector('h2').textContent).join(' · ')))
      .on('mouseenter',(_,e)=>highlight(e)).on('mouseleave',()=>{tip.hidden=true;highlight(selected)})
      .on('click',(_,e)=>{tip.hidden=true;selected=e;highlight(e);show(e)});
    dots.on('mousemove',(event,n)=>tooltip(event,names.get(n.id),edges.filter(e=>e.target===n).length+' upstream · '+edges.filter(e=>e.source===n).length+' downstream'))
      .on('mouseenter',(_,n)=>highlight(null,n)).on('mouseleave',()=>{tip.hidden=true;highlight(selected)})
      .on('click',(_,n)=>focus(n.id));
    svg.on('click.reset',event=>{if(event.target===svg.node()){selected=null;highlight();hint()}});
    function hint(){
      panel.textContent=current?'Select an arrow for evidence. Select the same lab again to return to the network.':'Source → user of the work. Select a lab to focus, or an arrow to see the evidence. Larger circles have more neighbors.';
    }
    if(edges.length===1)show(edges[0]);else hint();
  }
  let timer;
  window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(draw,180)});
  return draw;
}
