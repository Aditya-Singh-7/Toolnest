'use client';
import { useEffect } from 'react';
import { attach, type PilotPage, type PilotTool, type Transfer } from '@/lib/pdf-pilot';

type PilotWindow = Window & { toolnestPdfPilot?: (page: PilotPage) => void };

/** Offers the backend to public/toolnest.js. Renders nothing. */
export default function PdfPilot({ api, tool, transfer }: { api: string; tool: PilotTool; transfer: Transfer }) {
  useEffect(() => {
    const target = window as PilotWindow;
    let end = () => {};
    const leave = () => end();
    target.toolnestPdfPilot = (page) => { end(); end = attach(api, tool, page, transfer); };
    addEventListener('pagehide', leave);
    return () => { delete target.toolnestPdfPilot; removeEventListener('pagehide', leave); leave(); };
  }, [api, tool, transfer]);
  return null;
}
