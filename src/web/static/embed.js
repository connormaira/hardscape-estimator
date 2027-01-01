// <script src="https://HOST/static/embed.js" data-contractor="ID"></script>
(function () {
  var me = document.currentScript;
  var id = me && me.getAttribute("data-contractor");
  if (!id) { console.error("Request form: data-contractor is missing"); return; }
  var host = new URL(me.src).origin;
  var frame = document.createElement("iframe");
  frame.src = host + "/c/" + encodeURIComponent(id);
  frame.title = "Request an estimate";
  frame.style.cssText = "width:100%;height:900px;border:0;display:block";
  // Some site builders run pasted code as a page of its own, which puts this
  // script in the head, where a frame would never show.
  if (me.parentNode === document.head) {
    document.addEventListener("DOMContentLoaded", function () { document.body.append(frame); });
  } else {
    me.parentNode.insertBefore(frame, me.nextSibling);
  }
  window.addEventListener("message", function (m) {
    if (m.source !== frame.contentWindow || !m.data || typeof m.data.requestFormHeight !== "number") return;
    frame.style.height = Math.min(Math.max(m.data.requestFormHeight, 300), 8000) + "px";
    if (m.data.done) frame.scrollIntoView({ block: "start" });
  });
})();
