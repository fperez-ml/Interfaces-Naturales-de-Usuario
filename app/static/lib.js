const startBtn = document.getElementById("startBtn");
const statusEl = document.getElementById("status");
const annotatedView = document.getElementById("annotatedView");
const logEl = document.getElementById("log");
const video = document.getElementById("rawVideo");
const canvas = document.getElementById("captureCanvas");
const ctx = canvas.getContext("2d");

let ws;

function addLog(source, text) {
  const li = document.createElement("li");
  li.innerHTML = `<span class="badge">${source}</span> ${text}`;
  logEl.prepend(li);
}

function speak(text) {
  if (!text || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
}

startBtn.onclick = async () => {
  startBtn.disabled = true;
  statusEl.textContent = "Connecting...";
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${protocol}://${window.location.host}/ws`);
  ws.onopen = async () => {
    statusEl.textContent = "Connected — Listening & tracking...";
    speak("System ready.");

    // 1. Start Webcam Stream -> Python Backend (Optional if no camera exists)
    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) {
        throw new Error("MediaDevices API unavailable");
      }
      const devices = await navigator.mediaDevices.enumerateDevices();
      const hasCamera = devices.some(d => d.kind === "videoinput");
      if (!hasCamera) {
        addLog("Notice", "No camera detected on Windows — running in Voice-Only mode.");
      } else {
        const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        video.srcObject = stream;
        setInterval(() => {
          if (ws.readyState === WebSocket.OPEN && ws.bufferedAmount === 0 && video.readyState >= 2) {
            ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
            ws.send(JSON.stringify({ type: "frame", image: canvas.toDataURL("image/jpeg", 0.7) }));
          }
        }, 100);
      }
    } catch (err) {
      addLog("Notice", `Camera unavailable (${err.name}) — continuing in Voice-Only mode.`);
    }

    // 2. Start Speech Recognition -> Python Backend
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = false;
      recognition.lang = "en-US";
      recognition.onresult = (event) => {
        const transcript = event.results[event.results.length - 1][0].transcript;
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "voice", transcript }));
        }
      };
      recognition.onend = () => recognition.start();
      recognition.start();
    } else {
      addLog("Notice", "Use Chrome or Edge for built-in speech recognition.");
    }
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "vision") {
      annotatedView.src = msg.image;
      if (msg.triggered) {
        addLog("Gesture", msg.gesture);
        speak(msg.reply);
      }
    } else if (msg.type === "action") {
      addLog(msg.source, msg.command);
      speak(msg.reply);
    }
  };
  
  ws.onclose = () => {
    statusEl.textContent = "Disconnected from container.";
    startBtn.disabled = false;
  };
};