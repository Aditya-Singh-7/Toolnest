'use client';
import { useEffect } from 'react';
import { attach, type PilotPage, type PilotTool } from '@/lib/pdf-pilot';

type PilotWindow = Window & { toolnestPdfPilot?: (page: PilotPage) => void };

/** Development only: offers the backend to public/toolnest.js. Renders nothing. */
export default function PdfPilot({ api, tool }: { api: string; tool: PilotTool }) {
  useEffect(() => {
    const target = window as PilotWindow;
    let end = () => {};
    const leave = () => end();
    target.toolnestPdfPilot = (page) => { end(); end = attach(api, tool, page); };
    addEventListener('pagehide', leave);
    return () => { delete target.toolnestPdfPilot; removeEventListener('pagehide', leave); leave(); };
  }, [api, tool]);
  return null;
}
