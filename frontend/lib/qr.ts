// QR reader for the check-in camera. ZXing (WebAssembly) instead of the browser's own
// BarcodeDetector, which Safari on iPhone doesn't have. jsQR was tried first and could not
// read slightly blurry or grainy pictures, which is what a camera at the door gives.

let ready: Promise<(image: ImageData) => Promise<string | null>> | null = null;

/** Loads the reader once (about 1 MB, only when the camera is opened). */
export function loadQrReader() {
  ready ??= (async () => {
    const { prepareZXingModule, readBarcodes } = await import("zxing-wasm/reader");
    // Served from our own site; by default the library downloads it from a public CDN.
    const wasm = new URL("zxing-wasm/reader/zxing_reader.wasm", import.meta.url).href;
    await prepareZXingModule({ overrides: { locateFile: () => wasm }, fireImmediately: true });
    return async (image: ImageData) => {
      const [code] = await readBarcodes(image, { formats: ["QRCode"], maxNumberOfSymbols: 1 });
      return code?.isValid ? code.text.trim() || null : null;
    };
  })().catch((e) => {
    ready = null; // let the next tap try again
    throw e;
  });
  return ready;
}
