// Le schéma et les requêtes restent sur le serveur de la session en cours.
window.SwaggerUIBundle({
  url: "/openapi.json",
  dom_id: "#swagger-ui",
  validatorUrl: null,
  queryConfigEnabled: false,
  deepLinking: true,
  filter: true,
  defaultModelsExpandDepth: -1,
  displayRequestDuration: true,
});
