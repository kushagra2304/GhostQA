const SIZES = [
  { size: "S", chest: "86-91 cm", waist: "71-76 cm" },
  { size: "M", chest: "96-101 cm", waist: "81-86 cm" },
  { size: "L", chest: "106-111 cm", waist: "91-96 cm" },
  { size: "XL", chest: "116-121 cm", waist: "101-106 cm" },
];

export default function SizeGuidePage() {
  return (
    <article className="max-w-2xl space-y-4">
      <h1 className="text-2xl font-bold">Size guide</h1>
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-stone-300">
            <th className="py-2">Size</th>
            <th className="py-2">Chest</th>
            <th className="py-2">Waist</th>
          </tr>
        </thead>
        <tbody>
          {SIZES.map((s) => (
            <tr key={s.size} className="border-b border-stone-200">
              <td className="py-2">{s.size}</td>
              <td className="py-2">{s.chest}</td>
              <td className="py-2">{s.waist}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </article>
  );
}
