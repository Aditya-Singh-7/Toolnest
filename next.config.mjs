export default {
  output: 'export', trailingSlash: true, images: { unoptimized: true },
  // Written into the code, so that a build without it drops the backend's part of the pages completely.
  env: { BACKEND_IN_BUILD: process.env.BACKEND_IN_PRODUCTION === 'true' ? 'yes' : 'no' },
};
