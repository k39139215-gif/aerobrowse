(() => {
const state = {generation:'', epoch:0, captured:0, nodes:new Map(), documents:new Map(), document, url:location.href};
const observer = new MutationObserver(records => {state.epoch += records.length});
observer.observe(document, {subtree:true,childList:true,attributes:true,characterData:true});
const epoch = () => {state.epoch += observer.takeRecords().length;return state.epoch};
const parentElement = el => el.assignedSlot || el.parentElement || el.getRootNode().host || (el.ownerDocument!==document?el.ownerDocument.defaultView?.frameElement:null);
const excluded = el => {
 for(let node=el;node;node=parentElement(node)){
  if(node.matches('[hidden],[inert],[aria-hidden="true"],script,style,template,noscript,svg,path,meta,link,input[type="hidden"]'))return true;
  const style=getComputedStyle(node);if(style.display==='none'||style.visibility==='hidden'||style.visibility==='collapse')return true;
 }
 return false;
};
const visible = el => el.isConnected && el.getClientRects().length>0 && !excluded(el);
const disabled = el => el.matches(':disabled,[aria-disabled="true" i]');
const safeURL = (raw,base=location.href) => {try {const u=new URL(raw,base);if(!['http:','https:'].includes(u.protocol))return '';u.username='';u.password='';u.search='';u.hash='';return u.href}catch{return ''}};
const labelText = (node,controls=false) => {
 if(node.nodeType===Node.TEXT_NODE)return node.textContent;
 if(node.nodeType!==Node.ELEMENT_NODE||excluded(node)||node.matches('input,textarea,select')||(controls&&node.matches('button')))return '';
 return Array.from(node.childNodes).map(child=>labelText(child,controls)).join('');
};
// Use the element's own tree for references. Do not cross frames or shadow roots.
const referenceText = target => {
 if(!target || excluded(target))return '';
 const walker=target.ownerDocument.createTreeWalker(target,NodeFilter.SHOW_ALL);
 const parts=[];
 let count=0,length=0;
 while(walker.nextNode()){
  if(++count>64)return '';
  const node=walker.currentNode;
  if(node.nodeType!==Node.TEXT_NODE || !node.parentElement || node.parentElement.closest('textarea,select,input') || excluded(node.parentElement))continue;
  if((length+=node.length)>160)return '';
  parts.push(node.data);
 }
 return parts.join(' ').replace(/\s+/g,' ').trim();
};
const language=/^[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}$/i;
const tokens={
 'aria-disabled':/^(true|false)$/, 'aria-busy':/^(true|false)$/,
 'aria-expanded':/^(true|false)$/, 'aria-selected':/^(true|false)$/,
 'aria-pressed':/^(true|false|mixed)$/, 'aria-checked':/^(true|false|mixed)$/,
 'aria-current':/^(true|false|page|step|location|date|time)$/,
 'aria-invalid':/^(true|false|grammar|spelling)$/,
 'aria-haspopup':/^(true|false|menu|listbox|tree|grid|dialog)$/,
 inputmode:/^(none|text|decimal|numeric|tel|search|email|url)$/
};
const declarations = (el,tag,type,label,root) => {
 const out={required:el.hasAttribute('required'),readonly:el.hasAttribute('readonly'),multiple:el.hasAttribute('multiple')};
 const get=key=>el.getAttribute(key)||'';
 const context=[];
 for(let p=el.parentElement;p && context.length<4;p=p.parentElement){
  if(p.matches('del,ins,strong,em,mark,q,aside,blockquote'))context.push(p.localName);
 }
 if(context.length)out.context=context;
 for(const key of Object.keys(tokens)){
  const value=get(key).toLowerCase();
  if(tokens[key].test(value))out[key]=value;
 }
 if(language.test(get('lang')))out.lang=get('lang');
 if(/^(?:(?:Alt|Control|Shift|Meta)\+){1,4}[a-zA-Z0-9]$/.test(get('aria-keyshortcuts')))out['aria-keyshortcuts']=get('aria-keyshortcuts');
 if(/^-?[0-9]{1,9}$/.test(get('tabindex')))out.tabindex=get('tabindex');
 const title=get('title').trim();
 if(title && title!==label && title.length<=160 && !title.includes('://'))out.title=title;
 if(tag==='a'){
  if(language.test(get('hreflang')))out.hreflang=get('hreflang');
  if(/^_(blank|self|parent|top)$/i.test(get('target')))out.target=get('target').toLowerCase();
  const rel=get('rel').toLowerCase().split(/\s+/).filter(s=>/^(alternate|author|bookmark|external|help|license|next|nofollow|noopener|noreferrer|prev|search|tag)$/.test(s));
  if(rel.length)out.rel=[...new Set(rel)].sort().join(' ');
  if(el.hasAttribute('download')){
   out.download=true;
   const ext=/\.(pdf|csv|tsv|txt|json|xml|zip|png|jpg|xlsx|docx)$/i.exec(get('download'));
   if(ext)out.download_type=ext[1].toLowerCase();
  }
 }
 if(el.matches('input,textarea,select,button')){
  if(tag==='input' && ['number','range'].includes(type)){
   for(const key of ['min','max','step']){
    const value=get(key);
    if(value.length<=32 && (/^-?(?:[0-9]+\.)?[0-9]+$/.test(value) || (key==='step' && value==='any')))out[key]=value;
   }
  }
  for(const key of ['minlength','maxlength'])if(/^[0-9]{1,9}$/.test(get(key)))out[key]=get(key);
  const autofill=get('autocomplete').trim().replace(/\s+/g,' ').toLowerCase();
  if(/^(?:(?:shipping|billing) )?(?:on|off|name|given-name|family-name|email|tel|postal-code|country|street-address|address-line1|address-line2|username|new-password|current-password|one-time-code)$/.test(autofill))out.autocomplete=autofill;
  if(el.hasAttribute('form') && el.form){
   const owner=referenceText(el.form);
   if(owner && owner.length<=160)out.form_owner=owner;
  }
 }
 for(const [key,field] of [['aria-describedby','description'],['aria-controls','controls']]){
  if(!el.hasAttribute(key))continue;
  const refs=get(key).trim().split(/\s+/,5);
  if(refs.length>4)continue;
  const text=refs.map(id=>referenceText(root.getElementById?.(id))).filter(Boolean).join(' ');
  if(text && text.length<=160)out[field]=text;
 }
 return out;
};
const metadata = el => {
 const tag=el.tagName.toLowerCase(),type=(el.getAttribute('type')||'').toLowerCase();
 const root=el.getRootNode();
 const referenced=(el.getAttribute('aria-labelledby')||'').split(/\s+/).filter(Boolean).map(id=>{const node=root.getElementById?.(id);return node?labelText(node):''}).join(' ');
 const labels=Array.from(el.labels||[]).map(label=>labelText(label,true)).join(' ');
 const label=(referenced.trim()||el.getAttribute('aria-label')?.trim()||labels||labelText(el)||el.getAttribute('alt')||el.getAttribute('title')||el.getAttribute('placeholder')||'').replace(/\s+/g,' ').trim();
 const role=el.getAttribute('role')||({a:'link',button:'button',textarea:'textbox',select:'combobox',summary:'button'}[tag])||(tag==='input'?(type==='checkbox'?'checkbox':type==='radio'?'radio':'textbox'):'');
 return {tag,element_type:tag,label,accessible_name:label,role,input_type:type,disabled:disabled(el),visible:visible(el),value:null,checked:typeof el.checked==='boolean'?el.checked:null,href:el.hasAttribute('href')?safeURL(el.getAttribute('href'),el.baseURI):'',name:el.getAttribute('name')||'',attributes:declarations(el,tag,type,label,root)};
};
const selector='a[href],button,input:not([type="hidden"]),textarea,select,summary,[role="button"],[role="link"],[role="textbox"],[role="checkbox"],[role="combobox"],[role="radio"],[role="switch"],[role="menuitem"],[contenteditable="true"]';
// Chromium withholds contentDocument for inaccessible and sandboxed origins.
// A readable srcdoc inherits the embedding origin despite its about: URL.
const childDocument = frame => {
 try{
  const doc=frame.contentDocument;
  if(doc && (new URL(doc.URL).origin===location.origin ||
      (doc.URL==='about:srcdoc' && frame.hasAttribute('srcdoc'))))return doc;
 }catch{}
 return null;
};
const check = (entry,generation) => {
 if(state.document!==document || state.url!==location.href)return 'PAGE_NAVIGATED';
 if(generation!==state.generation)return 'STALE_ACTION_ID';
 if(!entry || !entry.node.isConnected || entry.node.ownerDocument!==entry.document)return 'STALE_ACTION_ID';
 for(const [doc,frame] of state.documents){
  if(frame&&(!frame.isConnected||childDocument(frame)!==doc))return 'STALE_ACTION_ID';
 }
 if(epoch()!==state.captured)return 'STALE_ACTION_ID';
 if(!visible(entry.node))return 'ELEMENT_NOT_VISIBLE';
 if(disabled(entry.node))return 'ELEMENT_DISABLED';
 if(JSON.stringify(metadata(entry.node))!==entry.fingerprint)return 'STALE_ACTION_ID';
 return null;
};
const fail = code => ({success:false,error:{code,message:'Action target state no longer matches the active snapshot'}});
const nativeSubmit=HTMLFormElement.prototype.requestSubmit;
const nativeClick=HTMLElement.prototype.click;
const nativeFocus=HTMLElement.prototype.focus;
const dispatch=EventTarget.prototype.dispatchEvent;
const send=(el,type)=>dispatch.call(el,new Event(type,{bubbles:true,composed:true}));
const setValue=(el,value)=>{const proto=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(el,value)};
// Probe only nodes encountered in the bounded, filtered snapshot walk. The
// first pass never leaves the renderer if a pending target needs more time.
const pendingFrame = frame => {
 try {
  if(!frame.hasAttribute('srcdoc') && (!frame.getAttribute('src') ||
     !['http:','https:'].includes(new URL(frame.src,frame.baseURI).protocol)))return false;
  const child=frame.contentDocument;
  return child!==null && (child.URL==='about:blank' || child.readyState==='loading');
 } catch {return false}
};
// A busy flag or an identified mount is a commitment to supply content.
// An empty semantic region alone is only a hint and may stay empty.
const pendingContent = (node,targets) => {
 if(node.localName==='iframe' && pendingFrame(node))return 'FRAME_TIMEOUT';
 if(node.matches('[aria-busy="true" i]'))return 'CONTENT_TIMEOUT';
 const doc=node.ownerDocument;
 if(!doc.scripts.length || !(node.id || node.localName.includes('-') ||
    node.matches('main,section,article,[role="main"],[role="region"]')))return null;
 const root=node.shadowRoot || node;
 for(const child of root.childNodes){
  if(child.nodeType===Node.ELEMENT_NODE || (child.nodeType===Node.TEXT_NODE && child.data.trim()))return null;
 }
 if(node.localName.includes('-') && node.matches(':defined'))return 'CONTENT_TIMEOUT';
 if(['app','root','__next'].includes(node.id))return 'CONTENT_TIMEOUT';
 if(node.id && mountTargets(doc,targets).has(node.id))return 'CONTENT_TIMEOUT';
 return node.matches('main,section,article,[role="main"],[role="region"]')?'optional':null;
};
// Collect literal targets once per document and pass. Never execute source.
const mountTargets = (doc,targets) => {
 if(targets.has(doc))return targets.get(doc);
 const ids=new Set();targets.set(doc,ids);
 let remaining=262144;
 for(const script of doc.scripts){
  if(script.src || script.noModule || !/^(?:module|(?:text|application)\/javascript)?$/i.test(script.type.trim()))continue;
  const code=script.textContent;
  if((remaining-=code.length)<0)break;
  const timer=/^(?:window\s*\.\s*)?setTimeout\s*\(\s*(?:function\s*\(\s*\)|\(\s*\)\s*=>)\s*\{?/;
  const body=code.trimStart().replace(timer,'').trimStart();
  const lookup=/^(?:(?:let|var|const)\s+(\w+)\s*=\s*)?document\s*\.\s*(querySelector|getElementById)\s*\(\s*(['"])([^'"]+)\3\s*\)/;
  const match=lookup.exec(body);
  if(!match)continue;
  let rest=body.slice(match[0].length).trimStart();
  if(match[1]){
   if(!rest.startsWith(';'))continue;
   rest=rest.slice(1).trimStart();
   if(!rest.startsWith(match[1]))continue;
   rest=rest.slice(match[1].length).trimStart();
  }
  if(!/^\.\s*(?:innerHTML|textContent|innerText)\s*=(?!=|>)/.test(rest))continue;
  if(match[2]==='getElementById')ids.add(match[4]);
  else if(match[4].startsWith('#'))ids.add(match[4].slice(1));
 }
 return ids;
};
const finishNavigation = async (pending,targets,links,deadline,generation,limit,waitMs,start) => {
 while(pending.some(node=>node.isConnected && pendingContent(node,targets)) ||
       links.some(node=>node.isConnected && !metadata(node).label && safeURL(node.href)===safeURL(location.href))){
  const left=deadline-performance.now();
  if(left<=0)break;
  await new Promise(resolve=>setTimeout(resolve,Math.min(20,left)));
 }
 // A new document can introduce another child. All passes share one deadline.
 return state.snapshot(generation,limit,waitMs,start);
};
state.snapshot = (generation,limit,waitMs=0,start=performance.now()) => {
 const initialDeadline=start+Math.min(waitMs,400);
 const optional=performance.now()<initialDeadline;
 const pending=[];
 const targets=new WeakMap();
 let required=null;
 state.generation=generation;state.nodes.clear();state.documents.clear();state.url=location.href;
 observer.disconnect();
 const actions=[];
 const output=document.implementation.createHTMLDocument('');
 let count=0,size=0;
 const seen=new Set();
 const observe=root=>observer.observe(root,{subtree:true,childList:true,attributes:true,characterData:true});
 const budget=(node,depth)=>{if(++count>100000||depth>128||(size+=node.nodeType===Node.TEXT_NODE?node.textContent.length:node.nodeName.length)>limit)throw new RangeError('snapshot limit')};
 const copy=(node,depth=0)=>{
  if(seen.has(node))return null;seen.add(node);budget(node,depth);
  if(node.nodeType===Node.TEXT_NODE)return output.createTextNode(node.textContent);
  if(node.nodeType!==Node.ELEMENT_NODE)return null;
  const tag=node.tagName.toLowerCase();
  // Head metadata has no layout box, but hidden/non-content descendants remain excluded.
  if(!['html','head','title'].includes(tag)&&excluded(node))return null;
  if(node.matches('[hidden],[inert],[aria-hidden="true"]'))return null;
  if(waitMs>0){
   const reason=pendingContent(node,targets);
   if(reason && reason!=='optional' && required!=='FRAME_TIMEOUT')required=reason;
   if(reason && (reason!=='optional' || optional) && pending.length<32)pending.push(node);
  }
  if(node.matches(selector)&&visible(node)){
   const data=metadata(node),id=generation+':'+(actions.length+1);
   state.nodes.set(id,{node,document:node.ownerDocument,fingerprint:JSON.stringify(data)});
   actions.push({...data,id,generation,executable:!data.disabled});
  }
  if(tag==='iframe'){
   const child=childDocument(node);
   if(child?.documentElement){
    state.documents.set(child,node);observe(child);
    const wrapper=output.createElement('section'),content=copy(child.body||child.documentElement,depth+1);
    if(content)wrapper.append(content);return wrapper;
   }
   const notice=output.createElement('iframe');notice.setAttribute('title',node.getAttribute('title')||'Cross-origin or unavailable frame');notice.setAttribute('src',safeURL(node.getAttribute('src')||'',node.baseURI));return notice;
  }
  const clone=output.createElement(tag);
  for(const attribute of Array.from(node.attributes)){
   size+=attribute.name.length+attribute.value.length;if(size>limit)throw new RangeError('snapshot limit');
   if(!attribute.name.startsWith('on')&&!['srcdoc','value'].includes(attribute.name))clone.setAttribute(attribute.name,attribute.value);
  }
  if(tag==='a'&&node.hasAttribute('href'))clone.setAttribute('href',safeURL(node.getAttribute('href'),node.baseURI));
  // The checked attribute is the source default. Live state belongs to the
  // action, so property-only changes remain action-only in snapshot diffs.
  if(tag==='input')clone.removeAttribute('checked');
  if(tag==='textarea')return clone;
  let children=node.childNodes;
  if(node.shadowRoot){observe(node.shadowRoot);children=node.shadowRoot.childNodes}
  if(tag==='slot'){const assigned=node.assignedNodes({flatten:true});if(assigned.length)children=assigned}
  for(const child of children){const item=copy(child,depth+1);if(item)clone.append(item)}
  return clone;
 };
 state.documents.set(document,null);observe(document);
 try{
  const html=copy(document.documentElement).outerHTML;
  if(new TextEncoder().encode(html).length>limit)throw new RangeError('snapshot limit');
  // A repeated group of unlabelled same-document links alongside a JS
  // notice can still be a loading skeleton after DOMContentLoaded.
  const links=[];
  if(waitMs && actions.length>=2 && /enable javascript/i.test(html)){
   const self=safeURL(location.href);
   for(const a of actions){
    if(a.tag==='a' && !a.label && a.href===self)links.push(state.nodes.get(a.id).node);
    if(links.length===32)break;
   }
   if(links.length<2)links.length=0;
   else required ||= 'CONTENT_TIMEOUT';
  }
  // Frames and speculative probes retain the original budget. Only a
  // positively pending mount may continue, under the same navigation clock.
  const deadline=required==='CONTENT_TIMEOUT' && !optional ? start+Math.min(waitMs,1200) : initialDeadline;
  if((pending.length || links.length) && (required || performance.now()<deadline)){
   state.nodes.clear();state.documents.clear();observer.disconnect();
   if(performance.now()>=deadline && required){
    if(optional && required==='CONTENT_TIMEOUT' && waitMs>400)return state.snapshot(generation,limit,waitMs,start);
    return {error:required};
   }
   return finishNavigation(pending,targets,links,deadline,generation,limit,waitMs,start);
  }
  state.captured=epoch();return {actions,url:state.url,html};
 }catch(error){state.nodes.clear();if(error instanceof RangeError)return {error:'HTML_TOO_LARGE'};throw error}
};
state.perform = args => {
 const entry=state.nodes.get(args.id),error=check(entry,args.generation);if(error)return fail(error);
 const el=entry.node,op=args.operation,value=args.value;
 if(op==='wait')return {success:true};
 if(op==='upload_transfer'){
  if(el.tagName!=='INPUT'||el.type!=='file')return fail('ACTION_TYPE_MISMATCH');
  const staged=globalThis.__aeroTransfer;
  if(!staged||staged.id!==value||staged.kind!=='upload'||staged.offset!==staged.size)return fail('TRANSFER_NOT_FOUND');
  const files=new DataTransfer();
  files.items.add(new File(staged.chunks,staged.name,{type:staged.mime}));
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'files').set.call(el,files.files);
  send(el,'input');send(el,'change');return {success:true,input_mode:'synthetic_dom'};
 }
 if(op==='upload'){
  if(el.tagName!=='INPUT'||el.type!=='file')return fail('ACTION_TYPE_MISMATCH');
  if(value.data.length>2796204)return fail('REQUEST_TOO_LARGE');
  const bytes=Uint8Array.from(atob(value.data),c=>c.charCodeAt(0)),transfer=new DataTransfer();
  if(bytes.length>2097152)return fail('REQUEST_TOO_LARGE');
  transfer.items.add(new File([bytes],value.name,{type:value.mime_type}));
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'files').set.call(el,transfer.files);
  send(el,'input');send(el,'change');return {success:true,input_mode:'synthetic_dom'};
 }
 if(op==='click'){nativeClick.call(el);return {success:true,input_mode:'synthetic_dom'}};
 if(op==='fill'){
  if(!['INPUT','TEXTAREA'].includes(el.tagName)||el.readOnly||['checkbox','radio','file','button','submit','reset','hidden'].includes(el.type))return fail('ACTION_TYPE_MISMATCH');
  nativeFocus.call(el);const after=check(entry,args.generation);if(after)return fail(after);
  setValue(el,value);send(el,'input');return {success:true,input_mode:'synthetic_dom'};
 }
 if(op==='select'){
  if(el.tagName!=='SELECT'||![...el.options].some(o=>o.value===value&&!o.disabled))return fail('ACTION_TYPE_MISMATCH');
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(el,value);send(el,'change');return {success:true,input_mode:'synthetic_dom'};
 }
 if(op==='check'){
  if(el.tagName!=='INPUT'||!['checkbox','radio'].includes(el.type))return fail('ACTION_TYPE_MISMATCH');
  if(el.type==='radio'&&!value)return fail('UNSUPPORTED_CAPABILITY');
  if(el.checked!==value)nativeClick.call(el);return {success:true,input_mode:'synthetic_dom'};
 }
 if(op==='press'){
  const named=['Enter','Escape','Tab','Backspace','Delete','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Home','End','Control+A','Meta+A'];
  const literal=typeof value==='string'&&Array.from(value).length===1&&!/[\u0000-\u001f\u007f]/u.test(value);
  if((!named.includes(value)&&!literal)||value==='Tab')return fail('UNSUPPORTED_CAPABILITY');
  const editable=['INPUT','TEXTAREA'].includes(el.tagName)&&!el.readOnly&&
    (el.tagName==='TEXTAREA'||['text','search','url','tel','password','email'].includes(el.type));
  if(!editable)return fail('ACTION_TYPE_MISMATCH');
  nativeFocus.call(el);const after=check(entry,args.generation);if(after)return fail(after);
  const selectAll=value==='Control+A'||value==='Meta+A',key=selectAll?'a':value;
  const eventData={key,bubbles:true,cancelable:true,ctrlKey:value==='Control+A',metaKey:value==='Meta+A'};
  const accepted=dispatch.call(el,new KeyboardEvent('keydown',eventData));
  if(!el.isConnected||state.document!==document||epoch()!==state.captured)return fail('STALE_ACTION_ID');
  if(accepted&&editable){
   const text=el.value,start=el.selectionStart,end=el.selectionEnd;
   if(start===null||end===null){if(literal||['Backspace','Delete','Home','End','ArrowLeft','ArrowRight'].includes(value)||selectAll)return fail('UNSUPPORTED_CAPABILITY')}
   else {
    const setSelection=Object.getPrototypeOf(el)===HTMLTextAreaElement.prototype?HTMLTextAreaElement.prototype.setSelectionRange:HTMLInputElement.prototype.setSelectionRange;
    if(selectAll)setSelection.call(el,0,text.length);
    else if(['Home','End','ArrowLeft','ArrowRight'].includes(value)){
     let position=start;
     if(value==='Home')position=0;
     if(value==='End')position=text.length;
     if(value==='ArrowLeft')position=start!==end?start:start-(Array.from(text.slice(0,start)).pop()?.length||0);
     if(value==='ArrowRight')position=start!==end?end:end+(Array.from(text.slice(end))[0]?.length||0);
     setSelection.call(el,position,position);
    } else if(literal||value==='Backspace'||value==='Delete'||(value==='Enter'&&el.tagName==='TEXTAREA')){
     let from=start,to=end,data=literal?value:value==='Enter'?'\n':'';
     const inputType=literal?'insertText':value==='Enter'?'insertLineBreak':value==='Backspace'?'deleteContentBackward':'deleteContentForward';
     if(start===end&&value==='Backspace')from-=Array.from(text.slice(0,start)).pop()?.length||0;
     if(start===end&&value==='Delete')to+=(Array.from(text.slice(end))[0]?.length||0);
     const permitted=dispatch.call(el,new InputEvent('beforeinput',{inputType,data:data||null,bubbles:true,cancelable:true,composed:true}));
     const changed=check(entry,args.generation);if(changed)return fail(changed);
     if(el.value!==text||el.selectionStart!==start||el.selectionEnd!==end)return fail('STALE_ACTION_ID');
     if(permitted){setValue(el,text.slice(0,from)+data+text.slice(to));setSelection.call(el,from+data.length,from+data.length);dispatch.call(el,new InputEvent('input',{inputType,data:data||null,bubbles:true,composed:true}))}
    }
   }
  }
  if(accepted && value==='Enter' && el.tagName==='INPUT' && el.form && !['button','submit','reset','file','checkbox','radio'].includes(el.type)){
   const submitter=[...el.form.elements].find(n=>n.type==='submit'&&!n.disabled);
   if(submitter)nativeClick.call(submitter);else nativeSubmit.call(el.form);
   return {success:true,input_mode:'synthetic_dom'};
  }
  dispatch.call(el,new KeyboardEvent('keyup',eventData));
  return {success:true,input_mode:'synthetic_dom'};
 }
 return fail('UNSUPPORTED_OPERATION');
};
state.dispose=()=>observer.disconnect();
return state;
})()
