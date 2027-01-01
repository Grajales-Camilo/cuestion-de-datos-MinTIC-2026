import { useEffect, useId, useState } from "react";

/** Título editable del documento (RF-102). Un título vacío no es válido: se
 * puede borrar para reescribirlo, pero al salir vuelve el último guardado. */
export function DocumentTitleField({ title, onChange }) {
  const inputId = useId();
  const [draft, setDraft] = useState(title);

  useEffect(() => {
    setDraft((current) => (current.trim() === title ? current : title));
  }, [title]);

  return (
    <div className="flex min-w-0 flex-col gap-cdt-1">
      <label htmlFor={inputId} className="text-cdt-sm font-cdt-bold text-cdt-slate-900">
        Título del documento
      </label>
      <input
        id={inputId}
        type="text"
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value);
          const next = event.target.value.trim();
          if (next !== "" && next !== title) onChange(next);
        }}
        onBlur={() => setDraft(title)}
        className="min-h-cdt-tap w-full min-w-0 rounded-cdt-md border border-cdt-slate-600 bg-cdt-white px-cdt-3 py-cdt-2 text-cdt-lg font-cdt-bold text-cdt-slate-900"
      />
    </div>
  );
}
