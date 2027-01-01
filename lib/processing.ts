// Where each tool processes files, and the words for it. This is the only place that decides which text is shown:
// it asks the same switch that connects a tool to the backend, so the text cannot differ from what the tool does.
// A published build without BACKEND_IN_PRODUCTION=true has no backend tools, so there every tool says "in your browser".
// The times below are the backend's defaults (UNUSED_UPLOAD_SECONDS, FILE_RETENTION_SECONDS, FILE_MAX_LIFETIME_SECONDS and
// METADATA_RETENTION_SECONDS in backend/app/core/config.py). Change them together.
import { cloudTools } from './pilot-config';

const CLOUD_TOOLS: string[] = cloudTools(process.env);
export const isCloud = (slug: string) => CLOUD_TOOLS.includes(slug);
/** The first text while every tool works in the browser, the second once at least one uploads files. */
export const byMode = <T>(browserOnly: T, mixed: T): T => (CLOUD_TOOLS.length ? mixed : browserOnly);

const NAMES: Record<string, string> = { 'rotate-pdf': 'Rotate PDF', 'compress-pdf': 'Compress PDF', 'extract-pdf-pages': 'Extract PDF Pages', 'delete-pdf-pages': 'Delete PDF Pages' };
export const CLOUD_NAMES = CLOUD_TOOLS.map((slug) => NAMES[slug]).join(', ');

const STAYS: Record<string, string> = {
  'pdf-tools': 'Your files stay on your device.',
  'image-tools': 'Your images stay on your device.',
  'text-tools': 'Your text stays on your device.',
  'developer-tools': 'Your input stays on your device.',
  'productivity-tools': 'What you generate stays on your device.',
  'calculator-tools': 'What you enter stays on your device.',
};
const SCANNED = ' The Scanned PDF method is different: it works in your browser and uploads nothing.';
const DELETED = 'The copies are deleted after your download, or at the latest about 2 hours after the upload.';

/** The label at the top of a tool page: [title, explanation]. */
export const label = (slug: string, category: string): [string, string] => (isCloud(slug)
  ? ['Secure cloud processing', `When you start, your PDF is uploaded to our server. ${DELETED}${slug === 'compress-pdf' ? SCANNED : ''}`]
  : ['Processed in your browser', STAYS[category]]);

export const cloudPrivacy = (slug: string) => `When you start this tool, your PDF is uploaded to our server and used only to make your result. Choosing a file does not upload it, and its real name is not sent. After your download, the page asks the server to delete the PDF and the result. Otherwise the PDF expires at the latest 1 hour after the upload and the result 1 hour after it was made, at the latest 2 hours after the upload. Expired copies cannot be opened any more and are normally deleted within 30 minutes. Files over 25 MB are not uploaded; you can process them in your browser instead.${slug === 'compress-pdf' ? SCANNED : ''} Avoid uploading highly sensitive documents unless you accept the risks.`;

export const uploadFaq = (slug: string): [string, string] => ['Are my files uploaded?', isCloud(slug)
  ? `Yes, when you start the tool. ${DELETED}${slug === 'compress-pdf' ? SCANNED : ''}`
  : 'No. Everything is processed in your browser and stays on your device.'];
