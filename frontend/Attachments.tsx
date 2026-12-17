import {useState} from 'react'

export function Photo({value,change}:{value?:string,change:(image:string)=>void}){
  const [message,setMessage]=useState('')
  return <div>
    <label>Private photo (optional)
      <input type="file" accept="image/jpeg,image/png,image/webp" onChange={async e=>{
        const input=e.currentTarget,file=input.files?.[0]
        if(!file)return
        change('')
        input.setCustomValidity('Wait for photo compression.')
        setMessage('Compressing photo…')
        try{
          if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>8_000_000)throw Error()
          const img=await createImageBitmap(file)
          const ratio=Math.min(1,1280/Math.max(img.width,img.height))
          const canvas=document.createElement('canvas')
          canvas.width=Math.max(1,Math.round(img.width*ratio))
          canvas.height=Math.max(1,Math.round(img.height*ratio))
          canvas.getContext('2d')!.drawImage(img,0,0,canvas.width,canvas.height)
          img.close()
          const encoded=canvas.toDataURL('image/jpeg',0.78).split(',')[1]
          if(encoded.length>2_000_000)throw Error()
          change(encoded);setMessage('')
        }catch{setMessage('Photo omitted. Choose a JPEG, PNG or WebP under 8 MB.')}
        finally{input.setCustomValidity('');input.value=''}
      }}/>
    </label>
    <p role="status">{message}</p>
    {value&&<div className="userbar"><img width="100" alt="Selected evidence" src={'data:image/jpeg;base64,'+value}/>
      <button type="button" className="outlineBtn" onClick={()=>change('')}>Remove photo</button></div>}
  </div>
}

export type Coordinates={latitude:number,longitude:number}
export function Position({value,change}:{value?:Coordinates,change:(position?:Coordinates)=>void}){
  const [message,setMessage]=useState('')
  return <>
    <p className="text-sm">Optional coordinates and photos are visible to officers. Keep personal details out of public text.</p>
    {value?<button type="button" className="outlineBtn" onClick={()=>change()}>Remove coordinates</button>:
    <button type="button" className="outlineBtn" onClick={()=>{
      if(!navigator.geolocation||!window.isSecureContext){
        setMessage('Location requires HTTPS or localhost. Use the address fields.');return
      }
      setMessage('Requesting permission…')
      navigator.geolocation.getCurrentPosition(({coords})=>{
        change({latitude:coords.latitude,longitude:coords.longitude});setMessage('')
      },()=>setMessage('Location unavailable. Your manual address is enough.'),{timeout:8000})
    }}>Use my current location</button>}
    {message&&<p role="status">{message}</p>}
  </>
}
