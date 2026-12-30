/** Records the voice and says, every frame, how loud it is. */
export type Recording = { stop: () => Promise<Blob | null>; cancel: () => void };

const KINDS = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"]; // Safari only has mp4

export async function listen(onLevel: (level: number) => void): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  const recorder = new MediaRecorder(stream, { mimeType: KINDS.find((k) => MediaRecorder.isTypeSupported(k)), audioBitsPerSecond: 48_000 });
  const chunks: Blob[] = [], began = performance.now();
  recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };

  const context = new AudioContext(), meter = context.createAnalyser(), samples = new Float32Array(1024);
  meter.fftSize = 1024;
  context.createMediaStreamSource(stream).connect(meter);
  void context.resume();
  let level = 0, loudest = 0, frame = 0;
  const measure = () => {
    frame = requestAnimationFrame(measure);
    meter.getFloatTimeDomainData(samples);
    const loud = Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length), goal = Math.min(1, Math.max(0, loud - .006) * 7) ** .7;
    loudest = Math.max(loudest, loud);
    level += (goal - level) * (goal > level ? .45 : .12); // quick to open, slow to close
    onLevel(level);
  };
  measure();
  recorder.start(1000);

  const release = () => { cancelAnimationFrame(frame); stream.getTracks().forEach((t) => t.stop()); void context.close(); onLevel(0); };
  return {
    stop: () => new Promise((done) => {
      recorder.onstop = () => {
        release();
        // silence never goes out: Whisper would make up a sentence for it
        done(performance.now() - began < 600 || loudest < .008 ? null : new Blob(chunks, { type: recorder.mimeType }));
      };
      if (recorder.state === "inactive") recorder.onstop(new Event("stop")); else recorder.stop();
    }),
    cancel: () => { if (recorder.state !== "inactive") recorder.stop(); release(); },
  };
}
