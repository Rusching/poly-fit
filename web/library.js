// Add curated RGB examples to the older workbenches through their upload path.
async function attachLibrary(){
  const nav=document.getElementById('labNav')
  const file=document.getElementById('image')||document.getElementById('file')
  const kind=document.getElementById('kind')
  if(!nav||!file)return
  if(!location.search.includes('portrait'))kind?.querySelector('option[value="portrait"]')?.remove()
  const list=await (await fetch('site/data/catalog.json')).json()
  if(list.featured){
    const ordered=new Map([...list.items,...(list.examples||[])].map(item=>[item.id,item]))
    list.items=[...list.featured.map(id=>ordered.get(id)),...list.items.filter(item=>!list.featured.includes(item.id))]
  }
  const select=document.createElement('select')
  select.setAttribute('aria-label','选择研究图库样例')
  select.style.cssText='color:#20231f;background:white;font:12px system-ui;padding:4px 7px;margin-left:16px;border:0;border-radius:4px'
  select.add(new Option('载入研究图库…',''))
  for(const item of list.items)select.add(new Option(item.title,item.id))
  nav.append(select)
  const status=document.createElement('span')
  status.setAttribute('role','status');nav.append(status)
  select.onchange=async()=>{
    const id=select.value
    if(!id)return
    select.disabled=true;status.textContent=''
    try{
      const response=await fetch('site/gallery/'+id+'.png')
      if(!response.ok)throw Error('图片不可用')
      const transfer=new DataTransfer()
      transfer.items.add(new File([await response.blob()],id+'.png',{type:'image/png'}))
      if(file.disabled||kind?.disabled)throw Error('请暂停当前计算并等待就绪')
      if(kind?.querySelector('option[value="custom"]'))kind.value='custom'
      file.files=transfer.files
      file.dispatchEvent(new Event('change'))
    }catch(error){status.textContent=' '+error.message}
    finally{select.disabled=false;select.value=''}
  }
}
attachLibrary().catch(console.error)
