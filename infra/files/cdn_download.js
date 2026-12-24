// CloudFront Function (cloudfront-js-2.0), viewer response, on the CDN's default
// cache behavior (infra/cdn.tf). A link to a CDN file with ?dl=<file name> is
// saved instead of opened: the response gets Content-Disposition: attachment
// with that name. Every other response is returned unchanged.
//
// The pages are on www and the files on cdn, another origin, so the browser
// ignores the link's own `download` attribute; this header is what makes it a
// download. The query string is not forwarded to S3 nor part of the cache key,
// so ?dl= is served from the same cached copy as the plain address. The
// function does not run on error responses (400 and above).
//
// Tested by web/jstests/cdn-download.test.js. Keep it to plain functions and
// no modules: CloudFront runs the file as it is.

var MAX_NAME = 150;

// The ?dl value as text. The docs do not say whether CloudFront hands it over
// percent-encoded, so decode it when it is ("+" is a space in a query string),
// and use it as it is when it is not valid percent-encoding.
function readName(raw) {
  var text = String(raw).replace(/\+/g, ' ');
  try {
    text = decodeURIComponent(text);
  } catch (e) {
    // Not percent-encoded: already plain text
  }
  return text;
}

// A file name safe to put in a header: no control characters, quotes,
// backslashes, slashes or percent signs, spaces collapsed, at most MAX_NAME
// characters.
function cleanName(text) {
  var name = text
    .replace(/[\u0000-\u001f\u007f"\\\/%]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return name.slice(0, MAX_NAME).trim();
}

// filename= takes ASCII only; filename*= carries the real name for browsers
// that read it (all current ones), so Hebrew titles survive.
function disposition(name) {
  if (!name) {
    return 'attachment';
  }
  var ascii = name.replace(/[^\u0020-\u007e]/g, '_');
  var encoded = encodeURIComponent(name).replace(/['()*]/g, function (c) {
    return '%' + c.charCodeAt(0).toString(16).toUpperCase();
  });
  return 'attachment; filename="' + ascii + '"; filename*=UTF-8\'\'' + encoded;
}

function handler(event) {
  var response = event.response;
  var dl = event.request.querystring.dl;
  if (!dl) {
    return response;
  }
  response.headers['content-disposition'] = {
    value: disposition(cleanName(readName(dl.value)))
  };
  return response;
}
