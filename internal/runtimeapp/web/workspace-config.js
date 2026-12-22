"use strict";
// The server substitutes this non-secret capability flag for this deployment.
const FINRUN_HISTORY_PRIMARY = false;
const FINRUN_RESEARCH_MODE = "";

function historyPageActive(page) {
  return historyState.active && (!FINRUN_HISTORY_PRIMARY ||
    (typeof primaryPages !== "undefined" && (primaryPages.current === page || primaryPages.current?.startsWith(page + "/"))));
}

function primaryAPI(path, options={}) {
  if (FINRUN_HISTORY_PRIMARY) path = path.replace(/^\/v1\/history\/(runs|monitors)(?=\/|\?|$)/, "/v1/$1");
  return api(path, {...options, primary:true});
}
