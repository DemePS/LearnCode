/** Translations for the pre-sign-in landing pitch only (the "Save yourself from tutorial hell"
 * screen) -- not the whole app, and not the examples browser it links to, which stays English for
 * now. A visitor's own objective, and the course the agent writes from it, are a separate thing
 * already covered by the fourth step's own text below: the agent writes in whatever language the
 * objective is in, or whatever the learner asks for, independent of what this pitch is shown in. */

export type LandingLang = "en" | "fr" | "es" | "de";

export interface LandingCopy {
  tagline: string;
  subhead: string;
  heroNotes: string[];
  howItWorks: string;
  steps: { title: string; text: string }[];
  signIn: string;
  seeExamples: string;
}

/** Order matches INTRO_STEPS's icons in App.tsx -- the icon is language-independent, so it is kept
 * there and zipped with this text by position. */
export const LANDING_COPY: Record<LandingLang, LandingCopy> = {
  en: {
    tagline: "Save yourself from tutorial hell.",
    subhead: "Describe what you want to build. An AI agent designs a real project around it, "
      + "grounded in an actual GitHub repository -- and you write every line yourself.",
    heroNotes: [
      "You get a description of the final architecture to build, for every project.",
      "The code is provided so you learn real software practices.",
      "Ask AI lets you ask questions directly about the project or the exercise you have open.",
    ],
    howItWorks: "Here's how it works:",
    steps: [
      {
        title: "Tell it what you want to build",
        text: 'One sentence is enough -- "I want to learn AI engineering with Python", "I want to '
          + 'learn data engineering on AWS", "I want to learn quantum computing with Rust". It may '
          + "ask one quick question first, including your experience level, so the project matches "
          + "where you are.",
      },
      {
        title: "An agent designs a real project, broken into exercises",
        text: "Each one is a hands-on coding task, grounded in real GitHub repositories rather than "
          + "an invented toy example.",
      },
      {
        title: "You write the code, on your own machine",
        text: "Every exercise shows you the full project files to copy in, one small change left "
          + "for you to make yourself, and the real commands to run -- with Ask AI there if you get "
          + "stuck.",
      },
      {
        title: "Written in any language of your choice",
        text: "The course itself can be written in English, French, Spanish, German, or any other "
          + "language -- just say so, or write your objective in that language.",
      },
    ],
    signIn: "Sign in with GitHub",
    seeExamples: "See some examples first",
  },
  fr: {
    tagline: "Échappez à l'enfer des tutoriels.",
    subhead: "Décris ce que tu veux construire. Un agent IA conçoit un vrai projet autour, ancré "
      + "dans un vrai dépôt GitHub -- et tu écris chaque ligne toi-même.",
    heroNotes: [
      "Vous avez une description de l'architecture finale à construire, pour chaque projet.",
      "Le code est fourni pour que vous appreniez les bonnes pratiques logicielles.",
      "Ask AI vous permet de poser vos questions directement sur le projet ou l'exercice ouvert.",
    ],
    howItWorks: "Voici comment ça marche :",
    steps: [
      {
        title: "Dites-lui ce que vous voulez construire",
        text: 'Une phrase suffit -- « je veux apprendre l\u2019ingénierie IA avec Python », « je veux '
          + 'apprendre l\u2019ingénierie des données sur AWS », « je veux apprendre l\u2019informatique '
          + "quantique avec Rust ». Il peut d'abord poser une question rapide, notamment sur votre "
          + "niveau d'expérience, pour que le projet corresponde à votre niveau.",
      },
      {
        title: "Un agent conçoit un vrai projet, découpé en exercices",
        text: "Chacun est un exercice de code concret, ancré dans de vrais dépôts GitHub plutôt que "
          + "dans un exemple inventé.",
      },
      {
        title: "Vous écrivez le code, sur votre propre machine",
        text: "Chaque exercice vous montre tous les fichiers du projet à copier, un petit changement "
          + "à faire vous-même, et les vraies commandes à lancer -- avec Ask AI pour vous aider en "
          + "cas de blocage.",
      },
      {
        title: "Rédigé dans la langue de votre choix",
        text: "Le cours lui-même peut être rédigé en anglais, français, espagnol, allemand, ou toute "
          + "autre langue -- il suffit de le préciser, ou d'écrire votre objectif dans cette langue.",
      },
    ],
    signIn: "Se connecter avec GitHub",
    seeExamples: "Voir des exemples d'abord",
  },
  es: {
    tagline: "Líbrate del infierno de los tutoriales.",
    subhead: "Describe lo que quieres construir. Un agente de IA diseña un proyecto real a partir "
      + "de eso, basado en un repositorio real de GitHub -- y tú escribes cada línea.",
    heroNotes: [
      "Tienes una descripción de la arquitectura final a construir, para cada proyecto.",
      "El código se proporciona para que aprendas buenas prácticas de software.",
      "Ask AI te permite preguntar directamente sobre el proyecto o el ejercicio abierto.",
    ],
    howItWorks: "Así es como funciona:",
    steps: [
      {
        title: "Dile qué quieres construir",
        text: 'Con una frase basta -- "quiero aprender ingeniería de IA con Python", "quiero '
          + 'aprender ingeniería de datos en AWS", "quiero aprender computación cuántica con Rust". '
          + "Puede que te haga una pregunta rápida primero, incluido tu nivel de experiencia, para "
          + "que el proyecto se ajuste a ti.",
      },
      {
        title: "Un agente diseña un proyecto real, dividido en ejercicios",
        text: "Cada uno es una tarea de programación práctica, basada en repositorios reales de "
          + "GitHub en vez de un ejemplo inventado.",
      },
      {
        title: "Tú escribes el código, en tu propia máquina",
        text: "Cada ejercicio te muestra todos los archivos del proyecto para copiar, un pequeño "
          + "cambio que debes hacer tú mismo, y los comandos reales para ejecutar -- con Ask AI ahí "
          + "si te atascas.",
      },
      {
        title: "Escrito en el idioma que elijas",
        text: "El curso en sí puede escribirse en inglés, francés, español, alemán o cualquier otro "
          + "idioma -- basta con decirlo, o escribir tu objetivo en ese idioma.",
      },
    ],
    signIn: "Iniciar sesión con GitHub",
    seeExamples: "Ver algunos ejemplos primero",
  },
  de: {
    tagline: "Erspar dir die Tutorial-Hölle.",
    subhead: "Beschreib, was du bauen willst. Ein KI-Agent entwirft ein echtes Projekt darum "
      + "herum, verankert in einem echten GitHub-Repository -- und du schreibst jede Zeile selbst.",
    heroNotes: [
      "Du bekommst eine Beschreibung der fertigen Architektur, die du bauen wirst, für jedes Projekt.",
      "Der Code wird bereitgestellt, damit du echte Software-Praktiken lernst.",
      "Mit Ask AI stellst du Fragen direkt zum geöffneten Projekt oder zur Übung.",
    ],
    howItWorks: "So funktioniert's:",
    steps: [
      {
        title: "Sag ihm, was du bauen willst",
        text: 'Ein Satz reicht -- "ich möchte KI-Engineering mit Python lernen", "ich möchte Data '
          + 'Engineering auf AWS lernen", "ich möchte Quantencomputing mit Rust lernen". Es stellt '
          + "dir vielleicht zuerst eine kurze Frage, etwa nach deinem Erfahrungslevel, damit das "
          + "Projekt zu dir passt.",
      },
      {
        title: "Ein Agent entwirft ein echtes Projekt, aufgeteilt in Übungen",
        text: "Jede davon ist eine praktische Programmieraufgabe, verankert in echten "
          + "GitHub-Repositories statt in einem erfundenen Beispiel.",
      },
      {
        title: "Du schreibst den Code, auf deiner eigenen Maschine",
        text: "Jede Übung zeigt dir alle Projektdateien zum Kopieren, eine kleine Änderung, die du "
          + "selbst vornimmst, und die echten Befehle zum Ausführen -- mit Ask AI zur Hilfe, falls du "
          + "nicht weiterkommst.",
      },
      {
        title: "Verfasst in der Sprache deiner Wahl",
        text: "Der Kurs selbst kann auf Englisch, Französisch, Spanisch, Deutsch oder in jeder "
          + "anderen Sprache verfasst werden -- sag es einfach, oder schreib dein Ziel in dieser "
          + "Sprache.",
      },
    ],
    signIn: "Mit GitHub anmelden",
    seeExamples: "Erst ein paar Beispiele ansehen",
  },
};

export const LANDING_LANGS: { code: LandingLang; label: string }[] = [
  { code: "en", label: "EN" },
  { code: "fr", label: "FR" },
  { code: "es", label: "ES" },
  { code: "de", label: "DE" },
];

export const LANDING_LANG_STORAGE_KEY = "learncode.landing_lang";

function isLandingLang(value: string): value is LandingLang {
  return value in LANDING_COPY;
}

/** A visitor's saved choice wins; absent that, the browser's own language if it's one of ours, else
 * English. Read once at mount (see App.tsx) -- this is a first-impression pitch, not something that
 * needs to react to the OS language changing mid-session. */
export function detectLandingLang(): LandingLang {
  try {
    const saved = localStorage.getItem(LANDING_LANG_STORAGE_KEY);
    if (saved && isLandingLang(saved)) return saved;
  } catch {
    // Private browsing / blocked storage -- fall through to browser detection.
  }
  const nav = (navigator.languages?.[0] ?? navigator.language ?? "en").slice(0, 2).toLowerCase();
  return isLandingLang(nav) ? nav : "en";
}
