import {snapPrice} from './exactGeometry';

/** Only the explicit copy action changes the editor. Never change a reviewed plan. */
export function botReferencePrice(mark:string,tick:string|undefined):string|null{
 try{return tick?snapPrice(mark,tick):null;}catch{return null;}
}
