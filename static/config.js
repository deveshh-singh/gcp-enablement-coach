// The settings that differ between environments. None of these are secret: a
// Firebase web key only names the project. The protection comes from Firebase's list
// of allowed sites and from the server checking every sign-in token.
window.COACH_CONFIG = {
  // On the public site the API is at another address. On staging, or a laptop, the
  // same service serves the page and the API, so the address is this one.
  API: location.hostname === "coach.devesh-singh.com"
    ? "https://coach-api-391985624624.asia-south1.run.app"
    : "",
  FIREBASE_SDK: "https://www.gstatic.com/firebasejs/12.19.0",
  FIREBASE_CONFIG: {
    apiKey: "AIzaSyCa0fMyIw730ZwtcZsPGhZRAyZ076wa1CY",
    authDomain: "enablement-coach-ds26.firebaseapp.com",
    projectId: "enablement-coach-ds26",
    appId: "1:391985624624:web:21daaa54538e74c8e99ff5",
  },
};
