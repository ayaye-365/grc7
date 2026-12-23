const root = document.getElementById("view-root");
const tabs = [...document.querySelectorAll(".tab")];

async function getJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Erreur HTTP ${response.status}`);
  }
  return response.json();
}

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = value == null ? "" : String(value);
  return element.innerHTML;
}

async function loadDashboard() {
  try {
    const data = await getJson("/api/dashboard");
    document.getElementById("document-count").textContent = String(data.documents ?? 0);
    document.getElementById("blocked-count").textContent = String(data.documents_blocked ?? 0);
    document.getElementById("risk-count").textContent = String(data.risks_open ?? 0);
    document.getElementById("control-count").textContent =
      `${String(data.controls_completion_percent ?? 0)}%`;
  } catch {
    // The page stays empty rather than inventing values.
  }
}

async function renderDocuments() {
  try {
    const data = await getJson("/api/documents");
    if (!data.documents.length) {
      root.innerHTML = `
        <article class="panel full-panel">
          <div class="panel-heading"><h2>Documents</h2></div>
          <div class="empty-state"><strong>Aucun document</strong><span>Importez un fichier pour démarrer l'analyse.</span></div>
        </article>`;
      return;
    }

    const rows = data.documents.map((document) => `
      <tr>
        <td>${escapeHtml(document.name)}</td>
        <td>${escapeHtml(document.classification || "C0")}</td>
        <td>${escapeHtml(document.status)}</td>
        <td>${escapeHtml(document.size_bytes || 0)} octets</td>
        <td><button class="button-secondary" data-review="${document.id}">Examiner</button></td>
      </tr>`).join("");

    root.innerHTML = `
      <article class="panel full-panel">
        <div class="panel-heading"><h2>Documents</h2><button class="button-secondary" id="go-upload">Ajouter</button></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Document</th><th>Niveau</th><th>Statut</th><th>Taille</th><th>Action</th></tr></thead>
          <tbody>${rows}</tbody>
        </table></div>
      </article>`;

    root.querySelector("#go-upload")?.addEventListener("click", () => activateTab("upload"));
    root.querySelectorAll("[data-review]").forEach((button) => {
      button.addEventListener("click", () => renderReview(Number(button.dataset.review)));
    });
  } catch (error) {
    root.innerHTML = `<article class="panel"><div class="error-state">${escapeHtml(error.message)}</div></article>`;
  }
}

async function renderReview(documentId) {
  try {
    const [data, config] = await Promise.all([
      getJson(`/api/detections/${documentId}`),
      getJson("/api/config/status"),
    ]);
    const rows = data.detections.map((item) => `
      <tr>
        <td><code>${escapeHtml(item.entity_type)}</code></td>
        <td>${escapeHtml(item.category)}</td>
        <td>${escapeHtml(item.masked_preview || "***")}</td>
        <td>${escapeHtml(item.confidence)}</td>
        <td>${escapeHtml(item.action)}</td>
      </tr>`).join("");

    root.innerHTML = `
      <article class="panel full-panel">
        <div class="panel-heading"><h2>Vérification du document ${documentId}</h2></div>
        <div class="review-actions">
          <button class="button-danger" data-decision="bloque">Bloquer</button>
          <button class="button-primary" data-decision="valide">Valider</button>
        </div>
        <div class="table-wrap">
          ${rows ? `<table><thead><tr><th>Type</th><th>Catégorie</th><th>Aperçu masqué</th><th>Confiance</th><th>Action</th></tr></thead><tbody>${rows}</tbody></table>`
            : `<div class="empty-state"><strong>Aucune donnée détectée</strong><span>Une analyse humaine reste obligatoire.</span></div>`}
        </div>
        ${config.ner?.corrections_enabled ? `
          <section class="panel correction-panel">
            <div class="panel-heading"><h3>Correction NER (données synthétiques uniquement)</h3></div>
            <form id="ner-correction-form" class="upload-form">
              <label for="correction-text">Phrase synthétique</label>
              <textarea id="correction-text" name="text" maxlength="5000" required></textarea>
              <label for="correction-category">Catégorie manquée</label>
              <select id="correction-category" name="entity_type" required>
                ${["PERSONNE", "CIN", "PASSEPORT", "TELEPHONE", "RIB", "IBAN", "ADRESSE",
                  "DATE_NAISSANCE", "ICE", "EMAIL", "CARTE_BANCAIRE", "ADRESSE_IP",
                  "API_KEY", "CLE_PRIVEE", "PLAQUE_MAROC", "SALAIRE"]
                  .map((category) => `<option value="${category}">${category}</option>`).join("")}
              </select>
              <p>Sélectionnez la valeur manquée dans la phrase pour enregistrer ses offsets exacts.</p>
              <label><input type="checkbox" name="synthetic_confirmation" required>
                Je confirme que cette phrase est entièrement synthétique.</label>
              <button class="button-secondary" type="submit">Enregistrer la correction</button>
            </form>
            <p id="correction-message" class="status-message" role="status"></p>
          </section>` : ""}
        <p id="review-message" class="status-message" role="status"></p>
      </article>`;

    root.querySelectorAll("[data-decision]").forEach((button) => {
      button.addEventListener("click", async () => {
        const form = new FormData();
        form.append("decision", button.dataset.decision);
        form.append("actor", "utilisateur-local");
        try {
          await getJson(`/api/documents/${documentId}/review`, { method: "POST", body: form });
          document.getElementById("review-message").textContent = "Décision enregistrée.";
          await loadDashboard();
        } catch (error) {
          document.getElementById("review-message").textContent = error.message;
        }
      });
    });

    const correctionForm = root.querySelector("#ner-correction-form");
    correctionForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const text = correctionForm.elements.namedItem("text");
      const message = document.getElementById("correction-message");
      if (text.selectionStart === text.selectionEnd) {
        message.textContent = "Sélectionnez la valeur à annoter dans la phrase.";
        return;
      }
      const form = new FormData(correctionForm);
      form.append("start", String(text.selectionStart));
      form.append("end", String(text.selectionEnd));
      form.append("actor", "utilisateur-local");
      try {
        await getJson("/api/ner/corrections", { method: "POST", body: form });
        message.textContent = "Correction synthétique enregistrée pour le prochain entraînement.";
        correctionForm.reset();
      } catch (error) {
        message.textContent = error.message;
      }
    });
  } catch (error) {
    root.innerHTML = `<article class="panel"><div class="error-state">${escapeHtml(error.message)}</div></article>`;
  }
}

function renderUpload() {
  root.innerHTML = `
    <article class="panel full-panel">
      <div class="panel-heading"><h2>Importer un document</h2></div>
      <form id="upload-form" class="upload-form">
        <label for="document-file">Fichier</label>
        <input id="document-file" name="file" type="file" required>
        <button class="button-primary" type="submit">Analyser</button>
      </form>
      <p id="upload-progress" class="status-message" role="status"></p>
    </article>`;

  document.getElementById("upload-form").addEventListener("submit", async (event) => {
    event.preventEvent?.();
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const progress = document.getElementById("upload-progress");
    progress.textContent = "Analyse locale en cours...";
    try {
      const result = await getJson("/api/documents", { method: "POST", body: form });
      progress.textContent = `Document ${result.document_id}: ${result.status}, niveau ${result.classification}, ${result.detections} détection(s).`;
      await loadDashboard();
    } catch (error) {
      progress.textContent = error.message;
    }
  });
}

async function renderRisks() {
  const data = await getJson("/api/risks");
  root.innerHTML = `
    <article class="panel full-panel"><div class="panel-heading"><h2>Risques</h2></div>
      ${data.risks.length ? `<div class="table-wrap"><table><thead><tr><th>Titre</th><th>Statut</th><th>Probabilité</th><th>Impact</th></tr></thead><tbody>${data.risks.map((risk) => `<tr><td>${escapeHtml(risk.title)}</td><td>${escapeHtml(risk.status)}</td><td>${escapeHtml(risk.probability)}</td><td>${escapeHtml(risk.impact)}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty-state"><strong>Aucun risque enregistré</strong></div>`}
    </article>`;
}

async function renderControls() {
  const data = await getJson("/api/controls");
  root.innerHTML = `
    <article class="panel full-panel"><div class="panel-heading"><h2>Conformité et contrôles</h2></div>
      ${data.controls.length ? `<div class="table-wrap"><table><thead><tr><th>Contrôle</th><th>Statut</th></tr></thead><tbody>${data.controls.map((control) => `<tr><td>${escapeHtml(control.title)}</td><td>${escapeHtml(control.status)}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty-state"><strong>Aucun contrôle enregistré</strong></div>`}
    </article>`;
}

async function renderAudit() {
  const data = await getJson("/api/audit");
  root.innerHTML = `
    <article class="panel full-panel"><div class="panel-heading"><h2>Journal d'audit</h2></div>
      ${data.events.length ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Acteur</th><th>Action</th><th>Cible</th><th>Résultat</th></tr></thead><tbody>${data.events.map((event) => `<tr><td>${escapeHtml(event.created_at)}</td><td>${escapeHtml(event.actor)}</td><td>${escapeHtml(event.action)}</td><td>${escapeHtml(event.target_type)} ${escapeHtml(event.target_id || "")}</td><td>${escapeHtml(event.result)}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty-state"><strong>Aucun événement</strong></div>`}
    </article>`;
}

function renderAssistant() {
  root.innerHTML = `
    <article class="panel full-panel">
      <div class="panel-heading"><h2>Assistant IA masqué</h2></div>
      <form id="llm-form" class="upload-form">
        <label for="llm-document">Identifiant du document</label>
        <input id="llm-document" name="document_id" type="number" min="1" required>
        <label for="llm-question">Question</label>
        <textarea id="llm-question" name="question" required></textarea>
        <button class="button-primary" type="submit">Envoyer au fournisseur</button>
      </form>
      <pre id="llm-result" class="llm-result" role="status"></pre>
    </article>`;

  document.getElementById("llm-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const documentId = form.get("document_id");
    const llmForm = new FormData();
    llmForm.append("question", form.get("question"));
    llmForm.append("actor", "utilisateur-local");
    const output = document.getElementById("llm-result");
    output.textContent = "Contrôle avant envoi...";
    try {
      const data = await getJson(`/api/documents/${documentId}/llm`, { method: "POST", body: llmForm });
      output.textContent = data.answer;
    } catch (error) {
      output.textContent = error.message;
    }
  });
}

function renderAdministration() {
  root.innerHTML = `
    <article class="panel full-panel">
      <div class="panel-heading"><h2>Administration</h2></div>
      <div class="admin-grid">
        <div><strong>Stockage</strong><span>Chiffrement local du fichier original</span></div>
        <div><strong>LLM distant</strong><span id="nvidia-configuration">Vérification de la configuration…</span></div>
        <div><strong>Base</strong><span>MariaDB grc7</span></div>
        <div><strong>Données sensibles</strong><span>Jamais affichées dans le journal</span></div>
      </div>
    </article>`;

  getJson("/api/config/status")
    .then((status) => {
      const nvidia = status.nvidia;
      let message;
      if (
        nvidia.api_key_configured
        && nvidia.model_configured
        && nvidia.base_url_configured
        && !nvidia.enabled
      ) {
        message = "Clé, URL et modèle présents; appels désactivés.";
      } else if (nvidia.ready) {
        message = "Activation autorisée; connexion fournisseur non vérifiée.";
      } else {
        message = "Configuration incomplète; appels bloqués.";
      }
      document.getElementById("nvidia-configuration").textContent = message;
    })
    .catch(() => {
      document.getElementById("nvidia-configuration").textContent =
        "État de configuration indisponible.";
    });
}

async function activateTab(view) {
  tabs.forEach((tab) => tab.classList.toggle("active", tab.dataset.view === view));
  try {
    if (view === "accueil") {
      window.location.reload();
    } else if (view === "upload") {
      renderUpload();
    } else if (view === "documents") {
      await renderDocuments();
    } else if (view === "risques") {
      await renderRisks();
    } else if (view === "conformite") {
      await renderControls();
    } else if (view === "assistant") {
      renderAssistant();
    } else if (view === "audit") {
      await renderAudit();
    } else if (view === "administration") {
      renderAdministration();
    }
  } catch (error) {
    root.innerHTML = `<article class="panel"><div class="error-state">${escapeHtml(error.message)}</div></article>`;
  }
}

tabs.forEach((tab) => {
  tab.addEventListener("click", () => activateTab(tab.dataset.view));
});

loadDashboard();
