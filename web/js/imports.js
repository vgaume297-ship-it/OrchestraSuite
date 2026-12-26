import { translate } from "./i18n.js";
// Formats communs au sélecteur d’accueil et aux transferts entre outils.
const audio = ["wav", "aiff", "aif", "flac"];
export const TOOLS = [
  { id: "articulations", title: "Articulations", group: "MIDI", formats: ["mid", "midi", "smf"],
    action: translate("Vérifier les noms et répartir les notes par articulation."), result: translate("MIDI trié") },
  { id: "humanizer", title: "Humanizer", group: "MIDI", formats: ["mid", "midi"],
    action: translate("Ajuster le rythme, les vélocités et les courbes de phrasé."), result: translate("MIDI humanisé") },
  { id: "calibration", title: translate("Niveaux"), group: translate("Mixage"), formats: [...audio, "mp3"],
    action: translate("Aligner les niveaux perçus et équilibrer les pupitres."), result: "Gains · ZIP" },
  { id: "stagecal", title: "Stage Calibrator", icon: "i-effectif", group: translate("Mixage"), formats: ["json"],
    action: translate("Placer les instruments sur scène et contrôler le panoramique."), result: translate("Plan stéréo") },
  { id: "sendcal", title: translate("Réverbération"), group: translate("Mixage"), formats: [...audio, "m4a"],
    action: translate("Calculer les envois à partir de deux exports par piste."), result: translate("Envois · dB") },
  { id: "tonalmatch", title: "TonalMatch", icon: "i-tonalmatch", group: translate("Mixage"), formats: [...audio, "mp3", "ogg"],
    action: translate("Comparer un mix à une référence et vérifier l’égalisation."), result: translate("Filtres · WAV") },
  { id: "ocr", title: translate("OCR de PDF"), group: "Documents", formats: ["pdf"],
    action: translate("Extraire le texte des PDF et reconnaître les scans sur Mac."), result: translate("Texte · TXT") },
  { id: "manuel", title: translate("Manuel") },
  { id: "settings", title: translate("Réglages") },
];

/** Un lot doit être accepté dans son intégralité par un même outil. */
export function compatibleTools(files) {
  if (!files.length) return [];
  const formats = [...new Set(files.map(file => file.name.match(/\.([^.]+)$/u)?.[1].toLowerCase()))];
  return TOOLS.filter(tool => tool.formats &&
    (files.length === 1 || (tool.group !== "MIDI" && tool.id !== "stagecal")) &&
    formats.every(ext => tool.formats.includes(ext)));
}

/** Déduplication dans le dépôt et par rapport aux PDF déjà en attente. */
export function newDocuments(queue, files) {
  const key = file => JSON.stringify([file.name, file.size, file.lastModified]);
  const known = new Set(queue.map(key));
  return files.filter(file => {
    const id = key(file);
    if (known.has(id)) return false;
    known.add(id);
    return true;
  });
}

/** Les anciennes sessions du serveur peuvent renvoyer une erreur MIDI sans détail. */
export function midiImportMessage(file, message, previous) {
  const reason = /^Fichier MIDI (?:invalide|illisible)\s*:/u.test(message)
    ? translate("Vérifiez que le fichier est complet ou exportez de nouveau la partition au format MIDI.")
    : message || translate("Impossible de lire ce fichier MIDI.");
  return `« ${file} » — ${reason}${previous ? translate(" Le MIDI précédent reste chargé.") : ""}`;
}

/** Évite d’afficher les chemins temporaires et les diagnostics bruts du décodeur. */
export function audioImportMessage(message) {
  if (!message || /Error opening|Format not recognised|System error:|LibsndfileError/i.test(message)) {
    return translate("Fichier audio illisible. Vérifiez le format ou exportez une nouvelle copie en WAV.");
  }
  return message;
}
