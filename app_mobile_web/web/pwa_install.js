(function () {
  var deferredPrompt = null;
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferredPrompt = e;
  });
  window.addEventListener('appinstalled', function () {
    deferredPrompt = null;
  });
  window.vaaniCanInstallPwa = function () {
    return deferredPrompt !== null;
  };
  window.vaaniPromptInstallPwa = function () {
    if (!deferredPrompt) {
      return Promise.resolve(false);
    }
    var p = deferredPrompt;
    deferredPrompt = null;
    p.prompt();
    return p.userChoice.then(function (choice) {
      return choice && choice.outcome === 'accepted';
    }).catch(function () {
      return false;
    });
  };
})();
