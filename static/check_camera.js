// "Test this computer", the camera (round 59): asks for the camera once so the teacher can press
// Allow on each laptop before the exam. One frame is shown on this page and nothing is saved or sent.
const $ = (id) => document.getElementById(id);

async function testCamera() {
  const out = $("camera-result");
  const img = $("camera-shot");
  img.hidden = true;
  out.textContent = "Asking for the camera. If the browser asks, choose Allow.";
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    out.textContent = "Camera not available: this browser cannot use a camera on this page. Use Chrome, and open the page from the same address as the exam.";
    return;
  }
  let stream = null;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    const v = document.createElement("video");
    v.muted = true;
    v.playsInline = true;
    v.srcObject = stream;
    await v.play();
    for (let i = 0; i < 60 && !v.videoWidth; i++) await new Promise((r) => setTimeout(r, 50));
    await new Promise((r) => setTimeout(r, 250));
    const c = document.createElement("canvas");
    c.width = Math.min(320, v.videoWidth || 320);
    c.height = Math.round(c.width * ((v.videoHeight || 240) / (v.videoWidth || 320)));
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    img.src = c.toDataURL("image/jpeg", 0.6);
    img.hidden = false;
    out.textContent = "The camera works. The exam can take its photos on this laptop.";
  } catch (e) {
    out.textContent = e && e.name === "NotAllowedError"
      ? "Camera blocked: allow the camera for this address in the browser (the camera icon in the address bar), then test again."
      : e && e.name === "NotFoundError" ? "No camera found on this laptop. The exam still works; the teacher will see that no photo was taken."
        : "Camera not available. The exam still works; the teacher will see that no photo was taken.";
  } finally {
    if (stream) stream.getTracks().forEach((t) => t.stop());
  }
}
$("camera-test").addEventListener("click", testCamera);
