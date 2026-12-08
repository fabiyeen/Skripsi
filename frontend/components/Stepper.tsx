const STEPS = ["Pilih kursi", "Data pemesan", "Pembayaran", "E-tiket"];

export default function Stepper({ current }: { current: number }) {
  return (
    <div className="stepper" aria-label={`Langkah ${current + 1} dari ${STEPS.length}`}>
      {STEPS.map((s, i) => (
        <span key={s} style={{ display: "contents" }}>
          {i > 0 && <span className="bar" />}
          <span className={`s${i === current ? " on" : i < current ? " done" : ""}`}>
            <i>{i < current ? "✓" : i + 1}</i><span className="lbl">{s}</span>
          </span>
        </span>
      ))}
    </div>
  );
}
