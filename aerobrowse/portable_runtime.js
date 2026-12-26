(() => {
const limit = 2 * 1024 * 1024;
const encode=value=>new TextEncoder().encode(JSON.stringify(value)).length;
const fail=code=>({error:code});
const storageValue = () => ({
  local: Object.fromEntries(Object.entries(localStorage)),
  session: Object.fromEntries(Object.entries(sessionStorage))
});
const replaceStorage = value => {
  for (const [area, storage] of [['local', localStorage], ['session', sessionStorage]]) {
    storage.clear();
    for (const [key, item] of Object.entries(value[area])) storage.setItem(key, item);
  }
};
return async args=>{
 if(!['http:','https:'].includes(location.protocol))return fail('NO_ACTIVE_PAGE');
 if (['apply', 'rollback', 'commit', 'check'].includes(args.action)) {
  const transaction = globalThis.__aeroPortableTransaction;
  if (!transaction || transaction.token !== args.token || transaction.origin !== location.origin) {
   return fail('STATE_CONTEXT_CHANGED');
  }
  if (args.action === 'check') return {success: true};
  if (args.action === 'commit') {
   delete globalThis.__aeroPortableTransaction;
   return {success: true, origin: location.origin};
  }
  if (args.action === 'rollback') {
   try {
    replaceStorage(transaction.before);
   } catch {
    return fail('STATE_ROLLBACK_FAILED');
   }
   delete globalThis.__aeroPortableTransaction;
   return {success: true, origin: location.origin};
  }
  try {
   replaceStorage(transaction.state);
  } catch {
   try {
    replaceStorage(transaction.before);
   } catch {
    return fail('STATE_ROLLBACK_FAILED');
   }
   return fail('STORAGE_FAILED');
  }
  return {success: true, origin: location.origin};
 }
 if(args.operation==='transfer')return (async args => {
  if (args.offset === undefined) args.offset = 0;
  if (args.mime_type === undefined) args.mime_type = 'application/octet-stream';
  const chunkLimit = 256 * 1024;
  const fileLimit = 16 * 1024 * 1024;
  const streamLimit = 1024 * 1024 * 1024;
  const rangeBytes = async (response, expected) => {
    const reader = response.body.getReader(), bytes = new Uint8Array(expected);
    let offset = 0;
    try {
      while (true) {
        const {done, value} = await reader.read();
        if (done) break;
        if (offset + value.length > expected) {
          await reader.cancel();
          return null;
        }
        bytes.set(value, offset);
        offset += value.length;
      }
      return offset === expected ? bytes : null;
    } finally {
      reader.releaseLock();
    }
  };
  const now = Date.now();
  const release = staged => {
    staged.chunks = [];
    staged.blob = null;
    staged.lastData = null;
    staged.cached = null;
    staged.controller?.abort();
    clearTimeout(staged.timer);
    removeEventListener('pagehide', staged.onPageHide);
    if (globalThis.__aeroTransfer === staged) delete globalThis.__aeroTransfer;
  };
  let transfer = globalThis.__aeroTransfer;
  if (transfer && (now - transfer.updated > 60000 || transfer.document !== document || transfer.url !== location.href)) {
    release(transfer);
    transfer = null;
  }
  if (!['upload_begin', 'upload_chunk', 'upload_finish', 'download_begin', 'download_stream_begin', 'download_chunk', 'cancel'].includes(args.action)) {
    return fail('INVALID_ARGUMENT');
  }
  if (!Number.isSafeInteger(args.offset) || args.offset < 0) return fail('INVALID_ARGUMENT');
  if (args.action.endsWith('_begin')) {
    if (transfer) return fail('TRANSFER_BUSY');
    let chunks = [], size = 0, mime = args.mime_type || 'application/octet-stream';
    let source, etag, cached;
    if (args.action === 'upload_begin') {
      if (!Number.isSafeInteger(args.size) || args.size < 0 || args.size > fileLimit) return fail('REQUEST_TOO_LARGE');
      size = args.size;
    } else {
      let url;
      try { url = new URL(args.url); } catch { return fail('INVALID_ARGUMENT'); }
      if (url.origin !== location.origin || url.username || url.password) return fail('INVALID_ARGUMENT');
      source = url.href;
      const streaming = args.action === 'download_stream_begin';
      const response = await fetch(url.href, {
        credentials: 'same-origin', cache: 'no-store',
        redirect: streaming ? 'error' : 'follow',
        headers: streaming ? {Range: `bytes=0-${chunkLimit - 1}`} : {}
      });
      if (!response.ok) return fail('DOWNLOAD_FAILED');
      mime = response.headers.get('content-type') || 'application/octet-stream';
      if (streaming) {
        etag = response.headers.get('etag');
        const range = response.headers.get('content-range')?.match(/^bytes (\d+)-(\d+)\/(\d+)$/);
        if (response.status !== 206 || !etag || etag.length > 1024 ||
            !/^"[\x21\x23-\x7e\x80-\xff]*"$/.test(etag) || !range ||
            Number(range[1]) !== 0 || !Number.isSafeInteger(Number(range[3])) ||
            Number(range[3]) < 1 || Number(range[3]) > streamLimit ||
            Number(range[2]) !== Math.min(chunkLimit, Number(range[3])) - 1) {
          await response.body?.cancel();
          return fail('RANGE_DOWNLOAD_UNSUPPORTED');
        }
        size = Number(range[3]);
        cached = await rangeBytes(response, Math.min(chunkLimit, size));
        if (!cached) return fail('INVALID_RESPONSE');
      } else {
      const reader = response.body.getReader();
      try {
        while (true) {
          const {done, value} = await reader.read();
          if (done) break;
          size += value.length;
          if (size > fileLimit) {
            await reader.cancel();
            return fail('RESPONSE_TOO_LARGE');
          }
          chunks.push(value);
        }
      } finally {
        reader.releaseLock();
      }
      }
    }
    const id = Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8, '0')).join('');
    transfer = {
      id, kind: args.action === 'upload_begin' ? 'upload' : 'download',
      name: args.name, mime, size, offset: 0, chunks, updated: Date.now(),
      url: location.href, document, source, etag, cached, cachedOffset: 0
    };
    if (transfer.kind === 'download' && !etag) {
      transfer.blob = new Blob(chunks, {type: mime});
      transfer.chunks = [];
    }
    globalThis.__aeroTransfer = transfer;
    const expire = () => {
      if (globalThis.__aeroTransfer !== transfer) return;
      const remaining = 60000 - (Date.now() - transfer.updated);
      if (remaining > 0) transfer.timer = setTimeout(expire, remaining);
      else release(transfer);
    };
    transfer.timer = setTimeout(expire, 60000);
    transfer.onPageHide = () => release(transfer);
    addEventListener('pagehide', transfer.onPageHide, {once: true});
    return {success: true, transfer_id: id, size, chunk_bytes: chunkLimit, mime_type: mime, offset: 0};
  }
  if (typeof args.transfer_id !== 'string' || !/^[0-9a-f]{32}$/.test(args.transfer_id)) return fail('INVALID_ARGUMENT');
  if (args.action === 'cancel') {
    if (transfer && transfer.id === args.transfer_id) {
      release(transfer);
    }
    return {success: true};
  }
  if (!transfer || transfer.id !== args.transfer_id) return fail('TRANSFER_NOT_FOUND');
  transfer.updated = now;
  if (args.action === 'upload_chunk') {
    if (transfer.kind !== 'upload' || typeof args.data !== 'string' || args.data.length > 349528 ||
        /[^A-Za-z0-9+/=]/.test(args.data)) {
      return fail('INVALID_ARGUMENT');
    }
    let binary;
    try { binary = atob(args.data); } catch { return fail('INVALID_ARGUMENT'); }
    if (btoa(binary) !== args.data) return fail('INVALID_ARGUMENT');
    const bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
    if (!bytes.length || bytes.length > chunkLimit) return fail('REQUEST_TOO_LARGE');
    if (args.offset === transfer.lastOffset && args.data === transfer.lastData) {
      return {success: true, offset: transfer.offset};
    }
    if (args.offset !== transfer.offset) return fail('TRANSFER_OFFSET_MISMATCH');
    if (bytes.length !== Math.min(chunkLimit, transfer.size - transfer.offset)) return fail('INVALID_ARGUMENT');
    transfer.chunks.push(bytes);
    transfer.lastOffset = args.offset;
    transfer.lastData = args.data;
    transfer.offset += bytes.length;
    return {success: true, offset: transfer.offset};
  }
  if (args.action === 'upload_finish') {
    if (transfer.kind !== 'upload' || transfer.offset !== transfer.size) return fail('TRANSFER_INCOMPLETE');
    if (!globalThis.__aeroState) return fail('STALE_ACTION_ID');
    const result = globalThis.__aeroState.perform({
      id: args.action_id, generation: args.generation || globalThis.__aeroState.generation,
      operation: 'upload_transfer', value: transfer.id
    });
    if (!result.success) return fail(result.error.code);
    release(transfer);
    return {success: true};
  }
  if (transfer.kind !== 'download' || args.offset > transfer.size) return fail('TRANSFER_OFFSET_MISMATCH');
  let bytes;
  if (transfer.etag) {
    if (transfer.busy) return fail('TRANSFER_BUSY');
    if (args.offset === transfer.size) bytes = new Uint8Array();
    else if (args.offset === transfer.cachedOffset) bytes = transfer.cached;
    else {
      transfer.busy = true;
      transfer.controller = new AbortController();
      try {
        const end = Math.min(args.offset + chunkLimit, transfer.size) - 1;
        const response = await fetch(transfer.source, {
          credentials: 'same-origin', cache: 'no-store', signal: transfer.controller.signal,
          redirect: 'error',
          headers: {Range: `bytes=${args.offset}-${end}`, 'If-Range': transfer.etag}
        });
        if (response.status !== 206 || response.headers.get('etag') !== transfer.etag ||
            response.headers.get('content-range') !== `bytes ${args.offset}-${end}/${transfer.size}`) {
          await response.body?.cancel();
          release(transfer);
          return fail('RANGE_DOWNLOAD_CHANGED');
        }
        bytes = await rangeBytes(response, end - args.offset + 1);
        if (!bytes) {
          release(transfer);
          return fail('INVALID_RESPONSE');
        }
        transfer.cached = bytes;
        transfer.cachedOffset = args.offset;
      } catch {
        release(transfer);
        return fail('DOWNLOAD_FAILED');
      } finally {
        transfer.busy = false;
      }
    }
  } else {
    bytes = new Uint8Array(await transfer.blob.slice(args.offset, args.offset + chunkLimit).arrayBuffer());
  }
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  const offset = args.offset + bytes.length;
  return {success: true, data: btoa(binary), offset, size: transfer.size, done: offset === transfer.size};
})(args);
 if(args.operation==='download'){
  let url;try{url=new URL(args.url)}catch{return fail('INVALID_ARGUMENT')}
  if(url.origin!==location.origin||url.username||url.password)return fail('INVALID_ARGUMENT');
  const response=await fetch(url.href,{credentials:'same-origin'});
  if(!response.ok)return fail('DOWNLOAD_FAILED');
  const reader=response.body.getReader(),chunks=[];let size=0;
  try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>limit){await reader.cancel();return fail('RESPONSE_TOO_LARGE')}chunks.push(value)}}finally{reader.releaseLock()}
  let binary='';for(const chunk of chunks)for(const byte of chunk)binary+=String.fromCharCode(byte);
  return {success:true,mime_type:response.headers.get('content-type')||'application/octet-stream',size,data:btoa(binary)};
 }
 if(args.action==='export'){
  const value={version:1,origin:location.origin,local:Object.fromEntries(Object.entries(localStorage)),session:Object.fromEntries(Object.entries(sessionStorage))};
  return encode(value)>limit?fail('RESPONSE_TOO_LARGE'):{value};
 }
 const s=args.state;
 if(!s||Array.isArray(s)||typeof s!=='object'||s.version!==1||s.origin!==location.origin||Object.keys(s).some(k=>!['version','origin','local','session','cookies'].includes(k)))return fail('INVALID_ARGUMENT');
 for(const area of ['local','session'])if(!s[area]||Array.isArray(s[area])||typeof s[area]!=='object'||Object.entries(s[area]).some(([k,v])=>typeof v!=='string'))return fail('INVALID_ARGUMENT');
 if(!Array.isArray(s.cookies)||s.cookies.length>100)return fail('INVALID_ARGUMENT');
 for(const c of s.cookies){
  if(!c||typeof c!=='object'||Object.keys(c).sort((a,b)=>a<b?-1:a>b?1:0).join(',')!=='httpOnly,name,path,sameSite,secure,value'||typeof c.name!=='string'||! /^[!#$%&'*+.^_`|~0-9A-Za-z-]+$/.test(c.name)||typeof c.value!=='string'||/[^\x21-\x7e]|[;,"\\]/.test(c.value)||typeof c.path!=='string'||!c.path.startsWith('/')||/[\x00-\x1f\x7f]/.test(c.path)||typeof c.secure!=='boolean'||typeof c.httpOnly!=='boolean'||!['Strict','Lax','None'].includes(c.sameSite))return fail('INVALID_ARGUMENT');
 }
 if(encode(s)>limit)return fail('REQUEST_TOO_LARGE');
 const token=Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
 globalThis.__aeroPortableTransaction={token,origin:location.origin,before:storageValue(),state:s};
 return {success:true,origin:location.origin,token};
};
})()
