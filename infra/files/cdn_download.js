// CloudFront Function (cloudfront-js-2.0), viewer response, on the CDN's default
// cache behavior (infra/cdn.tf). A link to a CDN file with ?dl=true is saved
// instead of opened: the response gets Content-Disposition: attachment, and the
// browser names the file after its address (yehoshua-1.mp3). Every other
// response is returned unchanged.
//
// The pages are on www and the files on cdn, another origin, so the browser
// ignores the link's own `download` attribute; this header is what makes it a
// download. The query string is not forwarded to S3 nor part of the cache key,
// so ?dl=true is served from the same cached copy as the plain address. The
// function does not run on error responses (400 and above).
//
// Tested by web/jstests/cdn-download.test.js. Keep it to plain functions and
// no modules: CloudFront runs the file as it is.

function handler(event) {
  var response = event.response;
  var dl = event.request.querystring.dl;
  if (dl && dl.value === 'true') {
    response.headers['content-disposition'] = { value: 'attachment' };
  }
  return response;
}
