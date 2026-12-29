'use client';
import { useEffect } from 'react';
import { attach, type RotatePage } from '@/lib/rotate-pilot';

type PilotWindow = Window & { toolnestRotatePilot?: (page: RotatePage) => void };

/** Development only: offers the backend to public/toolnest.js. Renders nothing. */
export default function RotatePilot({ api }: { api: string }) {
  useEffect(() => {
    const target = window as PilotWindow;
    let end = () => {};
    const leave = () => end();
    target.toolnestRotatePilot = (page) => { end(); end = attach(api, page); };
    addEventListener('pagehide', leave);
    return () => { delete target.toolnestRotatePilot; removeEventListener('pagehide', leave); leave(); };
  }, [api]);
  return null;
}
