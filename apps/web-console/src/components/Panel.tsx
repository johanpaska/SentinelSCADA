import React from "react";

interface Props {
  title: string;
  meta?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClass?: string;
}

/** Flat panel used across every HMI view: 1px border, plain title row, no decoration. */
export default function Panel({ title, meta, children, className = "", bodyClass = "p-3" }: Props) {
  return (
    <section className={`rounded-sm border border-line bg-panel ${className}`}>
      <header className="flex min-h-9 items-center justify-between gap-3 border-b border-line-soft px-3 py-1.5">
        <h2 className="text-[13px] font-medium text-ink">{title}</h2>
        {meta !== undefined && (
          <div className="flex items-center gap-2 text-[12px] text-ink-3">{meta}</div>
        )}
      </header>
      <div className={bodyClass}>{children}</div>
    </section>
  );
}
