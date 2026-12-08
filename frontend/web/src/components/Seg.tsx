import { useLayoutEffect, useRef, useState, type HTMLAttributes } from "react";

type Box = { x: number; y: number; w: number; h: number };

/**
 * Segmented toggle with a sliding thumb. Children are the existing <button aria-selected> items;
 * the thumb measures the selected one and glides to it whenever the selection changes.
 */
export function Seg({ className = "", children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  const ref = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState<Box | null>(null);
  const [animate, setAnimate] = useState(false);

  const measure = () => {
    const el = ref.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!el) { setBox(null); return; }
    const next = { x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight };
    setBox((b) => (b && b.x === next.x && b.y === next.y && b.w === next.w && b.h === next.h ? b : next));
  };

  // Re-measure after every render (selection or label changes) and when fonts or the layout resize.
  useLayoutEffect(measure);
  useLayoutEffect(() => {
    const root = ref.current;
    if (!root) return;
    const ro = new ResizeObserver(measure);
    ro.observe(root);
    root.querySelectorAll("button").forEach((b) => ro.observe(b));
    void document.fonts?.ready.then(measure);
    // Turn transitions on only after the first placement, so the thumb does not slide in from 0 on load.
    const t = requestAnimationFrame(() => setAnimate(true));
    return () => { ro.disconnect(); cancelAnimationFrame(t); };
  }, []);

  return (
    <div ref={ref} className={`seg ${box ? "has-thumb" : ""} ${className}`} {...rest}>
      {box && (
        <span className={`seg-thumb ${animate ? "anim" : ""}`} aria-hidden="true"
          style={{ width: box.w, height: box.h, transform: `translate(${box.x}px, ${box.y}px)` }} />
      )}
      {children}
    </div>
  );
}
