export const THEME_KEY = "ghostqa-theme";

/**
 * Runs before the page is painted, so there is no flash of the wrong theme. Uses the visitor's choice, or else
 * the system setting. Also marks the page as scripted (.js), which the scroll animations need.
 */
export const THEME_SCRIPT = `(function(){var d=document.documentElement;d.classList.add("js");var t;try{t=localStorage.getItem("${THEME_KEY}")}catch(e){}if(t?t==="dark":matchMedia("(prefers-color-scheme: dark)").matches)d.classList.add("dark")})()`;
