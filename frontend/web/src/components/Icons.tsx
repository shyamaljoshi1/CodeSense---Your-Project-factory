import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number };

function Svg({ size = 20, children, ...rest }: P) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      {children}
    </svg>
  );
}

export const IconFolder = (p: P) => <Svg {...p}><path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" /></Svg>;
export const IconChat = (p: P) => <Svg {...p}><path d="M21 12a8 8 0 01-11.6 7.1L3 20l1-4.6A8 8 0 1121 12z" /></Svg>;
export const IconChart = (p: P) => <Svg {...p}><path d="M4 19V5M4 19h16M8 15v-4M12 15V8M16 15v-6" /></Svg>;
export const IconTests = (p: P) => <Svg {...p}><path d="M9 12l2 2 4-4M5 4h14a1 1 0 011 1v14a1 1 0 01-1 1H5a1 1 0 01-1-1V5a1 1 0 011-1z" /></Svg>;
export const IconGauge = (p: P) => <Svg {...p}><path d="M4 17a8 8 0 1116 0M12 17l4-5" /></Svg>;
export const IconLock = (p: P) => <Svg size={14} strokeWidth={2} {...p}><path d="M6 11h12v9H6zM8 11V8a4 4 0 018 0v3" /></Svg>;
export const IconLogout = (p: P) => <Svg size={18} {...p}><path d="M9 4H5a1 1 0 00-1 1v14a1 1 0 001 1h4M16 8l4 4-4 4M20 12H9" /></Svg>;
export const IconMoon = (p: P) => <Svg size={18} {...p}><path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z" /></Svg>;
export const IconSun = (p: P) => (
  <Svg size={18} {...p}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></Svg>
);
export const IconPlus = (p: P) => <Svg size={16} strokeWidth={2.2} {...p}><path d="M12 5v14M5 12h14" /></Svg>;
export const IconSend = (p: P) => <Svg size={16} strokeWidth={2.2} {...p}><path d="M5 12h14M13 6l6 6-6 6" /></Svg>;
export const IconUpload = (p: P) => <Svg size={32} {...p}><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3" /></Svg>;
export const IconWarn = (p: P) => <Svg size={22} strokeWidth={2} {...p}><path d="M12 3l10 18H2L12 3zM12 10v5M12 18v.01" /></Svg>;
export const IconCheck = (p: P) => <Svg size={12} strokeWidth={3.2} {...p}><path d="M5 12l5 5 9-10" /></Svg>;
export const IconSideClose = (p: P) => <Svg {...p}><path d="M4 5h16v14H4zM9.5 5v14M16 10l-2 2 2 2" /></Svg>;
export const IconSideOpen = (p: P) => <Svg {...p}><path d="M4 5h16v14H4zM9.5 5v14M14 10l2 2-2 2" /></Svg>;
export const IconMenu = (p: P) => <Svg {...p}><path d="M4 7h16M4 12h16M4 17h16" /></Svg>;
export const IconArrow = (p: P) => <Svg size={16} {...p}><path d="M7 17L17 7M9 7h8v8" /></Svg>;
export const IconSpark = (p: P) => <Svg size={18} {...p}><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16z" /></Svg>;
export const IconMail = (p: P) => <Svg size={19} {...p}><path d="M4 6.5h16v11H4zM4.5 7l7.5 6 7.5-6" /></Svg>;
export const IconKey = (p: P) => <Svg size={19} {...p}><path d="M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 017 0v3" /></Svg>;
export const IconEye = (p: P) => <Svg size={19} {...p}><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zm9.5 3a3 3 0 100-6 3 3 0 000 6z" /></Svg>;
export const IconEyeOff = (p: P) => <Svg size={19} {...p}><path d="M3 3l18 18M10.6 6a9.6 9.6 0 011.4-.1C18 5.9 21.5 12 21.5 12a17 17 0 01-2.9 3.6M6.6 6.7A17.4 17.4 0 002.5 12S6 18.1 12 18.1c1.6 0 3-.4 4.3-1M9.9 9.9a3 3 0 004.2 4.2" /></Svg>;
export const IconList = (p: P) => <Svg size={18} {...p}><path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01" /></Svg>;
export const IconGrid = (p: P) => <Svg size={18} {...p}><path d="M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z" /></Svg>;
export const IconUser = (p: P) => <Svg size={19} {...p}><path d="M12 12a4 4 0 100-8 4 4 0 000 8zM4.5 20a7.5 7.5 0 0115 0" /></Svg>;
export const IconX = (p: P) => <Svg size={18} {...p}><path d="M6 6l12 12M18 6L6 18" /></Svg>;

/** CodeSense mark from the brand pack: a "C" around a blue dot. Black on light surfaces, white on dark (see .logo-mark in styles.css). */
export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg className="logo-mark" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" style={{ flex: "none" }}>
      <rect width="64" height="64" rx="16" fill="currentColor" />
      <path d="M45.44 18.56A19 19 0 1 0 45.44 45.44" fill="none" style={{ stroke: "var(--logo-ink)" }} strokeWidth="8" strokeLinecap="round" />
      <circle cx="32" cy="32" r="8" style={{ fill: "var(--logo-dot)" }} />
    </svg>
  );
}

/* "CodeSense" letterforms from the brand pack (codesense-black.svg), drawn in currentColor. */
const WORDMARK: Array<[string, string]> = [
  ["translate(80.00 49) scale(0.04800 -0.04800)", "M332 -14Q202 -14 126.0 58.5Q50 131 50 266V434Q50 569 126.0 641.5Q202 714 332 714Q461 714 531.5 643.5Q602 573 602 450V444H472V454Q472 516 437.5 556.0Q403 596 332 596Q262 596 222.0 553.0Q182 510 182 436V264Q182 191 222.0 147.5Q262 104 332 104Q403 104 437.5 144.5Q472 185 472 246V264H602V250Q602 127 531.5 56.5Q461 -14 332 -14Z"],
  ["translate(109.71 49) scale(0.04800 -0.04800)", "M306 -14Q232 -14 173.0 16.0Q114 46 80.0 103.0Q46 160 46 240V256Q46 336 80.0 393.0Q114 450 173.0 480.0Q232 510 306 510Q380 510 439.0 480.0Q498 450 532.0 393.0Q566 336 566 256V240Q566 160 532.0 103.0Q498 46 439.0 16.0Q380 -14 306 -14ZM306 98Q364 98 402.0 135.5Q440 173 440 243V253Q440 323 402.5 360.5Q365 398 306 398Q248 398 210.0 360.5Q172 323 172 253V243Q172 173 210.0 135.5Q248 98 306 98Z"],
  ["translate(137.89 49) scale(0.04800 -0.04800)", "M270 -14Q211 -14 159.5 15.5Q108 45 77.0 102.0Q46 159 46 240V256Q46 337 77.0 394.0Q108 451 159.0 480.5Q210 510 270 510Q315 510 345.5 499.5Q376 489 395.0 473.0Q414 457 424 439H442V700H568V0H444V60H426Q409 32 373.5 9.0Q338 -14 270 -14ZM308 96Q366 96 405.0 133.5Q444 171 444 243V253Q444 325 405.5 362.5Q367 400 308 400Q250 400 211.0 362.5Q172 325 172 253V243Q172 171 211.0 133.5Q250 96 308 96Z"],
  ["translate(167.31 49) scale(0.04800 -0.04800)", "M296 -14Q222 -14 165.5 17.5Q109 49 77.5 106.5Q46 164 46 242V254Q46 332 77.0 389.5Q108 447 164.0 478.5Q220 510 294 510Q367 510 421.0 477.5Q475 445 505.0 387.5Q535 330 535 254V211H174Q176 160 212.0 128.0Q248 96 300 96Q353 96 378.0 119.0Q403 142 416 170L519 116Q505 90 478.5 59.5Q452 29 408.0 7.5Q364 -14 296 -14ZM175 305H407Q403 348 372.5 374.0Q342 400 293 400Q242 400 212.0 374.0Q182 348 175 305Z"],
  ["translate(193.81 49) scale(0.04800 -0.04800)", "M309 -14Q228 -14 166.0 15.0Q104 44 69.0 98.0Q34 152 34 228V256H164V228Q164 165 203.0 133.5Q242 102 309 102Q377 102 410.5 129.0Q444 156 444 198Q444 227 427.5 245.0Q411 263 379.5 274.5Q348 286 303 296L280 301Q208 317 156.5 341.5Q105 366 77.5 406.0Q50 446 50 510Q50 574 80.5 619.5Q111 665 166.5 689.5Q222 714 297 714Q372 714 430.5 688.5Q489 663 522.5 612.5Q556 562 556 486V456H426V486Q426 526 410.5 550.5Q395 575 366.0 586.5Q337 598 297 598Q237 598 208.5 575.5Q180 553 180 514Q180 488 193.5 470.0Q207 452 234.0 440.0Q261 428 303 419L326 414Q401 398 456.5 373.0Q512 348 543.0 307.0Q574 266 574 202Q574 138 541.5 89.5Q509 41 449.5 13.5Q390 -14 309 -14Z"],
  ["translate(221.70 49) scale(0.04800 -0.04800)", "M296 -14Q222 -14 165.5 17.5Q109 49 77.5 106.5Q46 164 46 242V254Q46 332 77.0 389.5Q108 447 164.0 478.5Q220 510 294 510Q367 510 421.0 477.5Q475 445 505.0 387.5Q535 330 535 254V211H174Q176 160 212.0 128.0Q248 96 300 96Q353 96 378.0 119.0Q403 142 416 170L519 116Q505 90 478.5 59.5Q452 29 408.0 7.5Q364 -14 296 -14ZM175 305H407Q403 348 372.5 374.0Q342 400 293 400Q242 400 212.0 374.0Q182 348 175 305Z"],
  ["translate(248.19 49) scale(0.04800 -0.04800)", "M70 0V496H194V431H212Q224 457 257.0 480.5Q290 504 357 504Q415 504 458.5 477.5Q502 451 526.0 404.5Q550 358 550 296V0H424V286Q424 342 396.5 370.0Q369 398 318 398Q260 398 228.0 359.5Q196 321 196 252V0Z"],
  ["translate(276.56 49) scale(0.04800 -0.04800)", "M276 -14Q179 -14 117.0 28.0Q55 70 42 148L158 178Q165 143 181.5 123.0Q198 103 222.5 94.5Q247 86 276 86Q320 86 341.0 101.5Q362 117 362 140Q362 163 342.0 175.5Q322 188 278 196L250 201Q198 211 155.0 228.5Q112 246 86.0 277.0Q60 308 60 357Q60 431 114.0 470.5Q168 510 256 510Q339 510 394.0 473.0Q449 436 466 376L349 340Q341 378 316.5 394.0Q292 410 256 410Q220 410 201.0 397.5Q182 385 182 363Q182 339 202.0 327.5Q222 316 256 310L284 305Q340 295 385.5 278.5Q431 262 457.5 231.5Q484 201 484 149Q484 71 427.5 28.5Q371 -14 276 -14Z"],
  ["translate(300.51 49) scale(0.04800 -0.04800)", "M296 -14Q222 -14 165.5 17.5Q109 49 77.5 106.5Q46 164 46 242V254Q46 332 77.0 389.5Q108 447 164.0 478.5Q220 510 294 510Q367 510 421.0 477.5Q475 445 505.0 387.5Q535 330 535 254V211H174Q176 160 212.0 128.0Q248 96 300 96Q353 96 378.0 119.0Q403 142 416 170L519 116Q505 90 478.5 59.5Q452 29 408.0 7.5Q364 -14 296 -14ZM175 305H407Q403 348 372.5 374.0Q342 400 293 400Q242 400 212.0 374.0Q182 348 175 305Z"]
];

export function Wordmark({ className = "", height = 20 }: { className?: string; height?: number }) {
  return (
    <svg className={`wordmark ${className}`} role="img" aria-label="CodeSense" viewBox="80 14 250 36"
      height={height} width={(height * 250) / 36} style={{ flex: "none" }}>
      {WORDMARK.map(([t, d], i) => <path key={i} transform={t} fill="currentColor" d={d} />)}
    </svg>
  );
}
