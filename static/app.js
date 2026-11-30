const $ = (id) => document.getElementById(id);
const MAX_FILE_BYTES = 5 * 1024 * 1024;
// The right-hand pane of the app window shows one of these at a time. The left-hand
// pane, where a quiz is started, stays in place.
const VIEWS = ["idle-view", "loading-view", "quiz-view", "results-view"];
const TABS = ["file", "link", "text"];

let quiz = null;
let answers = [];
let current = 0;

function make(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  // textContent, never innerHTML: model output must not be able to run as code.
  if (text !== undefined) element.textContent = text;
  return element;
}

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function bringIntoView(id) {
  $(id).scrollIntoView({ block: "start", behavior: reducedMotion.matches ? "auto" : "smooth" });
}

function showView(id) {
  VIEWS.forEach((view) => { $(view).hidden = view !== id; });
  // On a phone the pane sits below the start controls, so take the visitor to it.
  if (id !== "idle-view") bringIntoView("stage");
}

function showError(id, message) {
  $(id).textContent = message || "";
  $(id).hidden = !message;
}

// Addresses and Firebase settings live in config.js, the one file that changes
// between environments.
const { API, FIREBASE_SDK, FIREBASE_CONFIG } = window.COACH_CONFIG;

let firebase = null;
let user = null;

function showAccount(next) {
  user = next;
  // The visitor's own name, from their Google account. It's labelled, so it isn't read as the author.
  const name = user ? user.displayName || user.email || "" : "";
  $("locked-panel").hidden = Boolean(user);
  $("own-panel").hidden = !user;
  $("account-label").textContent = name ? "Signed in as" : "Signed in";
  $("account-name").textContent = name;
  $("account").hidden = !user;
  $("sign-out").hidden = !user;
  $("header-sign-in").hidden = Boolean(user);
}

// Loaded here rather than in a script tag, so a failure leaves the samples working.
async function startSignIn() {
  try {
    const [appSdk, authSdk] = await Promise.all([
      import(`${FIREBASE_SDK}/firebase-app.js`),
      import(`${FIREBASE_SDK}/firebase-auth.js`),
    ]);
    const auth = authSdk.getAuth(appSdk.initializeApp(FIREBASE_CONFIG));
    firebase = {
      signIn: () => authSdk.signInWithPopup(auth, new authSdk.GoogleAuthProvider()),
      signOut: () => authSdk.signOut(auth),
    };
    authSdk.onAuthStateChanged(auth, showAccount);
    $("sign-in").disabled = false;
    $("header-sign-in").disabled = false;
  } catch {
    showError("start-error", "Sign-in isn't available right now, but the sample quizzes still work.");
  }
}

async function send(path, options = {}) {
  let response;
  try {
    const headers = { ...options.headers };
    if (user) headers.Authorization = `Bearer ${await user.getIdToken()}`;
    response = await fetch(API + path, { method: "POST", ...options, headers });
  } catch {
    throw new Error("Couldn't reach the server. Please check your connection and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const fallback = response.status === 422
      ? "Please check what you entered and try again."
      : "Something went wrong. Please try again.";
    throw new Error(typeof data.detail === "string" ? data.detail : fallback);
  }
  return data;
}

const sendJson = (path, body) => send(path, {
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const JOB_NOTE = "A job posting takes longer, because the key skills are researched too. Allow up to two minutes.";

// Shows how long a quiz has taken. It doesn't pretend to know which step is running.
let ticker = null;

function startClock(showSteps) {
  const started = Date.now();
  $("loading-steps").hidden = !showSteps;
  $("loading-elapsed").textContent = "";
  ticker = setInterval(() => {
    const seconds = Math.round((Date.now() - started) / 1000);
    $("loading-elapsed").textContent = `${seconds} seconds so far`;
  }, 1000);
}

function stopClock() {
  clearInterval(ticker);
  ticker = null;
}

async function makeQuiz(title, request, note = JOB_NOTE) {
  showError("start-error", "");
  $("loading-title").textContent = title;
  $("loading-note").textContent = note;
  showView("loading-view");
  startClock(Boolean(note));
  try {
    quiz = await request();
    answers = quiz.questions.map(() => null);
    current = 0;
    renderJob(quiz.job);
    showView("quiz-view");
    renderQuestion();
  } catch (error) {
    showView("idle-view");
    showError("start-error", error.message);
    bringIntoView("start-view");
  } finally {
    stopClock();
  }
}

function renderJob(job) {
  $("job-box").hidden = !job;
  if (!job) return;
  $("job-role").textContent = job.role;
  $("job-closed").hidden = !job.closed;
  $("job-topics").replaceChildren(...job.topics.map((topic) => make("li", "", topic)));
}

function renderSources(job) {
  const sources = job ? job.sources : [];
  $("sources-box").hidden = sources.length === 0;
  $("sources-list").replaceChildren(...sources.map((source) => {
    const item = make("li");
    const link = make("a", "", source.title);
    link.href = source.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    item.append(link);
    return item;
  }));
}

function renderQuestion() {
  const total = quiz.questions.length;
  const question = quiz.questions[current];
  $("count-text").textContent = `Question ${current + 1} of ${total}`;
  $("bar").style.width = `${((current + 1) / total) * 100}%`;
  $("back-button").hidden = current === 0;
  $("next-button").textContent = current === total - 1 ? "See my score" : "Next";
  showError("quiz-error", "");

  const group = make("fieldset");
  const legend = make("legend", "", question.question);
  legend.tabIndex = -1;
  group.append(legend);
  question.options.forEach((option) => {
    const label = make("label", "option");
    const radio = make("input");
    radio.type = "radio";
    radio.name = "answer";
    radio.value = option;
    radio.checked = answers[current] === option;
    radio.addEventListener("change", () => { answers[current] = option; updateNext(); });
    label.append(radio, make("span", "", option));
    group.append(label);
  });
  $("question-holder").replaceChildren(group);
  updateNext();
  legend.focus({ preventScroll: true });
}

function updateNext() {
  $("next-button").disabled = answers[current] === null;
}

function scoreNote(score, total) {
  if (score === total) return "Every answer right.";
  if (score / total >= 0.6) return "A solid result. The notes below cover the rest.";
  return "The explanations below are the best place to start.";
}

function renderResults(result) {
  const circumference = 2 * Math.PI * 44;
  const share = result.total ? result.score / result.total : 0;
  $("ring-value").style.strokeDasharray = `${circumference * share} ${circumference}`;
  // A zero-length stroke with round ends still draws a dot, so hide it at zero.
  $("ring-value").toggleAttribute("hidden", share === 0);
  $("ring-text").textContent = `${result.score}/${result.total}`;
  $("ring").setAttribute("aria-label", `${result.score} out of ${result.total}`);
  $("score-title").textContent = `You scored ${result.score} out of ${result.total}`;
  $("score-note").textContent = scoreNote(result.score, result.total);

  const cards = result.results.map((item) => {
    const card = make("article", `result ${item.correct ? "right" : "wrong"}`);
    card.append(make("p", "verdict", item.correct ? "Correct" : "Not quite"));
    card.append(make("h3", "", item.question));
    if (!item.correct) {
      card.append(make("p", "line", `Your answer: ${item.your_answer ?? "Not answered"}`));
      card.append(make("p", "line", `Correct answer: ${item.correct_answer}`));
    }
    card.append(make("p", "why", item.explanation));
    return card;
  });
  $("result-list").replaceChildren(...cards);
  renderSources(result.job);
}

async function finish() {
  $("next-button").disabled = true;
  try {
    const result = await sendJson("/api/grade", { quiz_id: quiz.quiz_id, answers });
    renderResults(result);
    showView("results-view");
    $("score-title").focus({ preventScroll: true });
  } catch (error) {
    showError("quiz-error", error.message);
    updateNext();
  }
}

function selectTab(name, focus) {
  TABS.forEach((tab) => {
    const selected = tab === name;
    $(`tab-${tab}`).setAttribute("aria-selected", String(selected));
    $(`tab-${tab}`).tabIndex = selected ? 0 : -1;
    $(`body-${tab}`).hidden = !selected;
  });
  showError("start-error", "");
  if (focus) $(`tab-${name}`).focus();
}

function handleFile(file) {
  if (!file) return;
  if (file.size > MAX_FILE_BYTES) {
    showError("start-error", "That file is too large. The limit is 5 MB.");
    return;
  }
  const form = new FormData();
  form.append("file", file);
  makeQuiz("Reading your file", () => send("/api/quiz/file", { body: form }));
  $("file-input").value = "";
}

TABS.forEach((name, index) => {
  const tab = $(`tab-${name}`);
  tab.addEventListener("click", () => selectTab(name));
  tab.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    selectTab(TABS[(index + step + TABS.length) % TABS.length], true);
  });
});

const drop = $("drop");
drop.addEventListener("click", () => $("file-input").click());
$("file-input").addEventListener("change", (event) => handleFile(event.target.files[0]));
["dragenter", "dragover"].forEach((type) => drop.addEventListener(type, (event) => {
  event.preventDefault();
  drop.classList.add("over");
}));
["dragleave", "drop"].forEach((type) => drop.addEventListener(type, (event) => {
  event.preventDefault();
  drop.classList.remove("over");
}));
drop.addEventListener("drop", (event) => handleFile(event.dataTransfer.files[0]));

$("body-link").addEventListener("submit", (event) => {
  event.preventDefault();
  const link = $("link-input").value.trim();
  if (!link) return showError("start-error", "Please paste a link first.");
  makeQuiz("Reading the page", () => sendJson("/api/quiz/link", { link }));
});

$("body-text").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text-input").value;
  if (!text.trim()) return showError("start-error", "Please paste some text first.");
  makeQuiz("Writing your questions", () => sendJson("/api/quiz/text", { text }));
});

document.querySelectorAll("[data-sample]").forEach((button) => {
  button.addEventListener("click", () => {
    const path = `/api/samples/${button.dataset.sample}`;
    makeQuiz("Opening the quiz", () => send(path, { method: "GET" }), "");
  });
});

async function signIn() {
  showError("start-error", "");
  try {
    await firebase.signIn();
  } catch (error) {
    const changedTheirMind = ["auth/popup-closed-by-user", "auth/cancelled-popup-request"];
    if (changedTheirMind.includes(error.code)) return;
    showError("start-error", "Sign-in didn't finish. Please allow pop-ups for this site and try again.");
  }
}

$("sign-in").addEventListener("click", signIn);
$("header-sign-in").addEventListener("click", signIn);

$("sign-out").addEventListener("click", async () => {
  await firebase.signOut();
  showView("idle-view");
});

$("quiz-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (answers[current] === null) return;
  if (current === quiz.questions.length - 1) return finish();
  current += 1;
  renderQuestion();
});

$("back-button").addEventListener("click", () => { current -= 1; renderQuestion(); });

$("leave-button").addEventListener("click", () => {
  const answered = answers.some((answer) => answer !== null);
  if (answered && !confirm("Leave this quiz? Your answers won't be kept.")) return;
  showView("idle-view");
});
$("again-button").addEventListener("click", () => {
  showView("idle-view");
  bringIntoView("app");
});

// Shows which release is running. It also wakes the API, so a first quiz starts sooner.
fetch(`${API}/api/health`)
  .then((response) => response.json())
  .then((health) => { $("version").textContent = `Release ${health.version}.`; })
  .catch(() => {});

startSignIn();
