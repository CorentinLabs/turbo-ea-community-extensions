// Texts of the extension, one file per language of Turbo EA. English is the
// fallback: for a language an administrator adds, and for a missing text.
import ar from "./texts/ar.js";
import da from "./texts/da.js";
import de from "./texts/de.js";
import en from "./texts/en.js";
import es from "./texts/es.js";
import fr from "./texts/fr.js";
import it from "./texts/it.js";
import pt from "./texts/pt.js";
import ru from "./texts/ru.js";
import zh from "./texts/zh.js";

export const TEXTS = { ar, da, de, en, es, fr, it, pt, ru, zh };

/** Translate `key` for `locale`; `{name}` placeholders come from `values`. */
export function translate(locale, key, values) {
  const table = TEXTS[locale] || TEXTS[String(locale).split("-")[0]] || en;
  const text = table[key] ?? en[key] ?? key;
  // In one pass: a card's name may itself hold "{block}" or "$&".
  return text.replace(/\{(\w+)\}/g, (mark, name) => String(values?.[name] ?? mark));
}
