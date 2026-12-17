export const categories = ['Pothole','Garbage accumulation','Broken streetlight','Water leakage','Drainage problem','Other']
export const stages = ['Reported','Acknowledged','In Progress','Repair Completed']
export const nextAction = ['An officer will review your report.', 'The officer will begin work.', 'The officer will record completion.', 'Officer reported completion. No further action required.']
export type Complaint = {ref:string,category:string,street:string,landmark:string,description:string,status:string,created:string,review?:number,recurring?:number}
export type History = {events:{status:string,note:string,at:string}[],lifetime:{repair:string|null,intact:string|null,damage:string|null,bounds:number[]|null}}
export type RecordDetail = Complaint & History & {previous:string|null,linked:string|null}

export async function api<T>(path:string,key='',data?:object):Promise<T>{
  let response
  try {
    response = await fetch('/api/'+path,{
      method:data?'POST':'GET',cache:'no-store',signal:AbortSignal.timeout(8000),
      headers:{'Content-Type':'application/json',...(key?{Authorization:'Bearer '+key}:{})},
      body:JSON.stringify(data)
    })
  } catch {throw new Error('Connection interrupted. Check the local server and retry.')}
  if(!response.ok){
    const error = await response.json().catch(()=>({}))
    throw new Error(typeof error.detail==='string'? error.detail : 'Check your entries and try again.')
  }
  return response.json()
}

