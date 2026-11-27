import type {Geometry} from './drawings';

/** Transient drag geometry belongs to chart overlays, not the application state. */
export class DrawingPreview {
 current:Geometry|null=null;
 private listeners=new Set<()=>void>();
 set=(geometry:Geometry|null)=>{if(this.current===geometry)return;this.current=geometry;for(const listener of this.listeners)listener();};
 subscribe=(listener:()=>void)=>{this.listeners.add(listener);return()=>{this.listeners.delete(listener);};};
}
