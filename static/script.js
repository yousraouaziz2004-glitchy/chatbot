// CHU Mohammed VI — logique du chatbot (côté client)
let currentLanguage = "fr";

const language = document.getElementById("lang-select"); // 👈 corrigé (était "language")

if (language) {

    currentLanguage = localStorage.getItem("chu_lang") || "fr"; // 👈 corrigé (était "language")

    language.value = currentLanguage;

    language.addEventListener("change", function () {

        currentLanguage = this.value;

        localStorage.setItem("chu_lang", currentLanguage); // 👈 corrigé (était "language")

    });

}
const messagesEl = document.getElementById("messages");
const inputEl = document.getElementById("text-input");
const sendBtn = document.getElementById("send-btn");
const quickCards = document.querySelectorAll(".quick-card");

// Horodatage du message d'accueil, affiché uniquement une fois la page chargée
document.addEventListener("DOMContentLoaded", () => {
  const firstTime = messagesEl.querySelector(".msg-time");
  if (firstTime) firstTime.textContent = nowLabel();
});

function nowLabel() {
  return new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

function scrollToBottom() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function addMessage(text, sender, time, raw) {
  const bubble = document.createElement("div");
  bubble.className = `msg ${sender}`;
  const content = raw ? text : escapeHtml(text);
  bubble.innerHTML = `${content}<span class="msg-time">${time || nowLabel()}</span>`;
  messagesEl.appendChild(bubble);
  scrollToBottom();
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function showTyping() {
  const typing = document.createElement("div");
  typing.className = "typing";
  typing.id = "typing-indicator";
  typing.innerHTML = `
    <svg viewBox="0 0 40 16"><path d="M0 8 L12 8 L15 2 L19 14 L22 8 L40 8"/></svg>
    <span class="typing-label">écrit…</span>`;
  messagesEl.appendChild(typing);
  scrollToBottom();
}

function hideTyping() {
  const typing = document.getElementById("typing-indicator");
  if (typing) typing.remove();
}

async function sendMessage(text) {
  const message = text !== undefined ? text : inputEl.value.trim();
  if (!message) return;

  addMessage(message, "user");
  inputEl.value = "";
  sendBtn.disabled = true;
  showTyping();

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, lang: currentLanguage }), // 👈 corrigé : lang renvoyée
    });

    if (!response.ok) throw new Error("Réponse serveur invalide");

    const data = await response.json();
    hideTyping();
    addMessage(data.reply, "bot", data.time);
  } catch (err) {
    hideTyping();
    addMessage(
      "Désolé, une erreur est survenue. Merci de réessayer dans un instant.",
      "bot"
    );
    console.error(err);
  } finally {
    sendBtn.disabled = false;
    inputEl.focus();
  }
}

sendBtn.addEventListener("click", () => sendMessage());

inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendMessage();
});

quickCards.forEach((card) => {
  card.addEventListener("click", () => {
    const message = card.getAttribute("data-message");
    if (message) sendMessage(message);
  });
});

// ===== Menu "+" (5 actions) =====
const plusBtn = document.getElementById("plus-btn");
const plusMenu = document.getElementById("plus-menu");
const fileDocument = document.getElementById("file-document");
const filePhoto = document.getElementById("file-photo");

function openMenu() {
  plusMenu.classList.add("open");
  plusBtn.classList.add("open");
}
function closeMenu() {
  plusMenu.classList.remove("open");
  plusBtn.classList.remove("open");
}
function toggleMenu() {
  plusMenu.classList.contains("open") ? closeMenu() : openMenu();
}

plusBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  toggleMenu();
});

// Ferme le menu si on clique ailleurs sur la page
document.addEventListener("click", (e) => {
  if (!plusMenu.contains(e.target) && e.target !== plusBtn) closeMenu();
});

document.querySelectorAll(".plus-item").forEach((item) => {
  item.addEventListener("click", () => {
    closeMenu();
    handlePlusAction(item.getAttribute("data-action"));
  });
});

function handlePlusAction(action) {
  switch (action) {
    case "document":
      fileDocument.click();
      break;
    case "photo":
      filePhoto.click();
      break;
    case "location":
      shareLocation();
      break;
    case "urgence":
      sendMessage("J'ai une urgence");
      break;
    case "agent":
      sendMessage("Je souhaite parler à un agent humain");
      break;
  }
}

fileDocument.addEventListener("change", () => {
  if (fileDocument.files.length) {
    addMessage(`📎 Document envoyé : ${fileDocument.files[0].name}`, "user");
    addMessage(
      "Merci, votre document a bien été reçu. Un agent du CHU le consultera prochainement.",
      "bot"
    );
    fileDocument.value = "";
  }
});

filePhoto.addEventListener("change", () => {
  if (filePhoto.files.length) {
    addMessage(`📷 Photo envoyée : ${filePhoto.files[0].name}`, "user");
    addMessage(
      "Merci, votre photo a bien été reçue. Un agent du CHU la consultera prochainement.",
      "bot"
    );
    filePhoto.value = "";
  }
});

function shareLocation() {
  if (!navigator.geolocation) {
    addMessage(
      "La géolocalisation n'est pas disponible sur cet appareil.",
      "bot"
    );
    return;
  }
  addMessage("📍 Partage de ma position…", "user");
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      const { latitude, longitude } = pos.coords;
      const mapsUrl = `https://www.google.com/maps?q=${latitude},${longitude}`;
      addMessage(
        `Position reçue. <a href="${mapsUrl}" target="_blank" rel="noopener">Voir sur la carte</a>. L'hôpital le plus proche vous sera indiqué par notre équipe.`,
        "bot",
        null,
        true
      );
    },
    () => {
      addMessage(
        "Impossible d'accéder à votre position. Vérifiez que vous avez autorisé la géolocalisation.",
        "bot"
      );
    }
  );
}
// ===== Reconnaissance vocale =====

function startVoice() {

    const SpeechRecognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        alert("Votre navigateur ne supporte pas la reconnaissance vocale.");
        return;
    }

    const recognition = new SpeechRecognition();

    switch (currentLanguage) {

        case "fr":
            recognition.lang = "fr-FR";
            break;

        case "ar":
            recognition.lang = "ar-MA";
            break;

        case "dar": // 👈 corrigé (était "darija", qui ne correspondait à aucune valeur réelle)
            recognition.lang = "ar-MA";
            break;

        case "en":
            recognition.lang = "en-US";
            break;

        default:
            recognition.lang = "fr-FR";

    }
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.start();

    recognition.onresult = function(event) {

        const texte = event.results[0][0].transcript;

        inputEl.value = texte;

        sendMessage();

    };

    recognition.onerror = function(event) {

        alert("Erreur microphone : " + event.error);

    };

}