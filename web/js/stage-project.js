import { translate } from "./i18n.js";
/** Accepter un projet brut, un projet enregistré avec sa disposition ou une sauvegarde de la suite. */
export function stageRequest(data, layout, tolerance = 10) {
  const projet = data?.projet ?? data;
  if (!Array.isArray(projet?.pistes)) throw new Error(translate("Choisissez un projet de scène JSON contenant une liste de pistes."));
  const source = data.disposition ?? projet.disposition ?? layout;
  if (!source?.type) throw new Error(translate("Sélectionnez une disposition avant de charger cette liste de pistes."));
  const disposition = { type: source.type, variante: source.variante, tolerance: source.tolerance ?? tolerance };
  return { projet, disposition };
}

export async function readStageFile(file) {
  if (!file || !/\.json$/i.test(file.name)) throw new Error(translate("Choisissez un projet de scène au format JSON."));
  if (file.size > 2 * 1024 * 1024) throw new Error(translate("Le projet dépasse la limite de 2 Mio."));
  const content = await file.text();
  try {
    return JSON.parse(content.replace(/^\uFEFF/, ""));
  } catch {
    throw new Error(translate("Le contenu du fichier JSON est illisible. Vérifiez le projet d’origine."));
  }
}
