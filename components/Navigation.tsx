"use client";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", text: "Überblick" },
  { href: "/pruefen", text: "Prüfen" },
  { href: "/urteile", text: "Urteile" },
];

export default function Navigation() {
  const pfad = usePathname();
  return (
    <nav className="nav">
      {LINKS.map((l) => (
        <a key={l.href} href={l.href} className={pfad === l.href ? "aktiv" : ""}>
          {l.text}
        </a>
      ))}
    </nav>
  );
}
