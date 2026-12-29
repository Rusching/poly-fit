/** A portable recording keeps the exact source bytes and each evaluated state. */
export const limit = 320 * 1024 * 1024;
const names = ['init','step','move','pin','unpin','rejected'];

export function encode(bytes) {
  let raw = '';
  for (let i = 0; i < bytes.length; i += 24576) {
    raw += String.fromCharCode(...bytes.subarray(i, i + 24576));
  }
  return btoa(raw);
}

function decode(str) {
  const raw = atob(str);
  const result = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) result[i] = raw.charCodeAt(i);
  return result;
}

/** Read row views on demand so idle frames cost one contiguous array. */
function rows(values, offset, count, dim) {
  const result = [];
  for(let i = 0; i < count; i++, offset += dim) result.push(values.subarray(offset, offset+dim));
  return result;
}

export class Frame {
  constructor(item, n) {
    const data = item.data instanceof Float64Array ? item.data : new Float64Array(decode(item.data).buffer);
    this.n = n;
    this.v = (data.length - n*3) / 6;
    this.data = data;
    this.loss = item.loss;
    this.iteration = item.iteration;
    this.event = item.event;
    this.pins = item.pins;
  }
  get points() { return rows(this.data, 0, this.v, 2); }
  get colors() { return rows(this.data, this.v*2, this.n, 3); }
  get gradient() { return rows(this.data, this.v*2 + this.n*3, this.v, 2); }
  get delta() { return rows(this.data, this.v*4 + this.n*3, this.v, 2); }
  materialize() {
    const {points,colors,gradient,delta} = this;
    return {...this,points,colors,gradient,delta};
  }
}

export function frameSize(n, v) {
  return (n*3 + v*6)*8 + 24 + Math.ceil(v/64)*8;
}

/** Fixed stride enables length checks before decoding untrusted recordings. */
export function recording(config, faces, frames) {
  const v = frames[0].v;
  const header = new TextEncoder().encode(JSON.stringify({config, faces, v, length:frames.length}));
  const prefix = new Uint32Array([0x31424c50, header.length]);
  const parts = [prefix,header,new Uint8Array((8-header.length%8)%8)];
  const stride = frameSize(faces.length, v);
  for (const f of frames) {
    const meta = new Uint8Array(stride - f.data.byteLength);
    new Float64Array(meta.buffer,0,3).set([f.loss, f.iteration, names.indexOf(f.event)]);
    for(const pin of f.pins) meta[24+(pin>>3)] |= 1<<(pin&7);
    parts.push(meta,f.data);
  }
  return new Blob(parts, {type:'application/octet-stream'});
}

function check(valid) {
  if (!valid) throw new Error('实验记录损坏或格式不受支持');
}

export function readRecording(buffer) {
  check(buffer.byteLength <= limit + 6000000 && buffer.byteLength >= 8);
  const [magic, len] = new Uint32Array(buffer,0,2);
  check(magic === 0x31424c50 && len < 6000000);
  const {config,faces,v,length} = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer,8,len)));
  const {count, width, height, optimizer, seed, lr, rgb, label, steps} = config;
  check([count,width,height,seed,v,length,steps].every(Number.isInteger));
  check(count>=2 && count<=1000 && width>=2 && height>=2 && width<=1024 && height<=1024);
  check(seed>=0 && seed<=4294967295 && ['adam','sgd'].includes(optimizer) && Number.isFinite(lr) && lr>0);
  check(typeof label==='string' && label.length<=500 && typeof rgb==='string' && decode(rgb).length===3*width*height);
  check(v>=4 && v<=count*4+4 && length>=1 && length<=50000 && Array.isArray(faces) && faces.length===count);
  let edges = 0;
  for (const ring of faces) {
    check(Array.isArray(ring) && ring.length>=3 && ring.every(i=>Number.isInteger(i) && i>=0 && i<v));
    edges += ring.length;
  }
  check(edges <= 8*count+8);
  const stride = frameSize(count, v);
  let offset = 8 + Math.ceil(len/8)*8;
  check(offset + stride*length === buffer.byteLength);
  const frames = [];
  const meta = stride - (v*6 + count*3)*8;
  for(let k=0; k<length; k++,offset+=stride) {
    const [loss, iteration, id] = new Float64Array(buffer,offset,3);
    check(loss>=0 && loss<=1 && Number.isSafeInteger(iteration) && iteration>=0 && Number.isInteger(id) && names[id]);
    const bits = new Uint8Array(buffer,offset+24,meta-24);
    const pins = [];
    for(let i=0;i<v;i++) if(bits[i>>3] & (1<<(i&7))) pins.push(i);
    const data = new Float64Array(buffer,offset+meta, v*6+count*3);
    for(let j=0;j<data.length;j++){
      check(Number.isFinite(data[j]) && Math.abs(data[j])<=4096);
      if (j<2*v) check(data[j]>=-1e-7 && data[j] <= (j%2?height:width)+1e-7);
    }
    frames.push(new Frame({data,loss,iteration,event:names[id],pins},count));
  }
  return {config,faces,frames};
}

export function sourceCanvas(config) {
  const c = document.createElement('canvas');
  c.width=config.width; c.height=config.height;
  const ctx=c.getContext('2d');
  const image=ctx.createImageData(c.width,c.height);
  const rgb=decode(config.rgb);
  for(let i=0,j=0;i<rgb.length;i+=3,j+=4) {
    image.data[j]=rgb[i]; image.data[j+1]=rgb[i+1]; image.data[j+2]=rgb[i+2]; image.data[j+3]=255;
  }
  ctx.putImageData(image,0,0);
  return c;
}
