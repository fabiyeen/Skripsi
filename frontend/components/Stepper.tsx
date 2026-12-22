const STEPS = ["Pilih kursi", "Data pemesan", "Pembayaran", "E-tiket"];

export default function Stepper({ current }: { current: number }) {
  return (
    <ol className="stepper" aria-label={`Langkah ${current + 1} dari ${STEPS.length}: ${STEPS[current]}`}>
      {STEPS.map((s, i) => (
        <li key={s} style={{ display: "contents" }}>
          {i > 0 && <span className="bar" aria-hidden="true" />}
          <span className={`s${i === current ? " on" : i < current ? " done" : ""}`} aria-current={i === current ? "step" : undefined}>
            <i aria-hidden="true">{i < current ? "✓" : i + 1}</i><span className="lbl">{s}{i < current && <span className="sr-only"> (selesai)</span>}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
