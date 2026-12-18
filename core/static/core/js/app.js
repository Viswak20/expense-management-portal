/**
 * Expense Portal: AngularJS application core.
 *
 * The server decides everything about access: which pages a user may open (others
 * redirect to login or show 403), which action forms appear on a page, and where to
 * go after an action. This file only loads page data over AJAX and displays it.
 */
(function (angular) {
  "use strict";

  var app = angular.module("expenseApp", []);

  app.config(["$interpolateProvider", "$httpProvider", "$compileProvider",
    function ($interpolateProvider, $httpProvider, $compileProvider) {
      // Django templates already use {{ }}, so Angular bindings use [[ ]]
      $interpolateProvider.startSymbol("[[").endSymbol("]]");
      $httpProvider.defaults.xsrfCookieName = "csrftoken";
      $httpProvider.defaults.xsrfHeaderName = "X-CSRFToken";
      $httpProvider.defaults.headers.common["X-Requested-With"] = "XMLHttpRequest";
      $httpProvider.interceptors.push("httpActivity");
      $compileProvider.debugInfoEnabled(false);
    }]);

  app.run(["$rootScope", "$window", "toast", function ($rootScope, $window, toast) {
    // One-time messages queued by the server (e.g. "Expense submitted") arrive with the page
    var flash = $window.document.getElementById("flash-messages");
    if (flash) {
      angular.fromJson(flash.textContent).forEach(function (m) { toast.show(m.message, m.type); });
    }
    $rootScope.go = function (url) { $window.location.assign(url); };
  }]);

  // ----- HTTP -----

  /** Drives the top progress bar. A 401 means the session ended: reloading the page
   *  lets the server redirect to the login page. */
  app.factory("httpActivity", ["$q", "$rootScope", "$window", function ($q, $rootScope, $window) {
    $rootScope.pending = 0;
    function finished() { $rootScope.pending = Math.max(0, $rootScope.pending - 1); }
    return {
      request: function (config) { $rootScope.pending++; return config; },
      response: function (response) { finished(); return response; },
      responseError: function (response) {
        finished();
        if (response.status === 401) $window.location.reload();
        return $q.reject(response);
      }
    };
  }]);

  /** JSON API client. Errors become { status, message, errors: {field: [messages]} }. */
  app.factory("api", ["$http", "$q", function ($http, $q) {
    function data(response) { return response.data; }

    function failure(response) {
      var body = angular.isObject(response.data) ? response.data : {};
      return $q.reject({
        status: response.status,
        message: body.error || (response.status > 0 ? "Request failed (" + response.status + ")" : "Network error. Check your connection."),
        errors: body.errors || {}
      });
    }

    function clean(params) {
      var out = {};
      angular.forEach(params, function (value, key) { if (value !== undefined && value !== null && value !== "") out[key] = value; });
      return out;
    }

    return {
      get: function (url, params) {
        return $http.get(url, { params: clean(params) }).then(data, failure);
      },
      /** Posts a FormData (form fields + files) as multipart, like a normal form. */
      post: function (url, formData) {
        return $http.post(url, formData, {
          transformRequest: angular.identity,
          headers: { "Content-Type": undefined }
        }).then(data, failure);
      }
    };
  }]);

  /** Submits a server-rendered <form> over AJAX. Server-side validation errors are put on
   *  $scope.errors (shown under each field); on success the browser follows the redirect
   *  the server chose. $scope.busy disables the submit button meanwhile. */
  app.factory("submitForm", ["api", "toast", "$window", function (api, toast, $window) {
    return function ($scope, url, form) {
      $scope.busy = true;
      $scope.errors = {};
      return api.post(url, new FormData(form)).then(function (result) {
        $window.location.assign(result.redirect);
      }, function (err) {
        $scope.busy = false;
        $scope.errors = err.errors;
        toast.show(err.message, "error");
      });
    };
  }]);

  /** Keeps filters/tabs in the address bar so a refresh or shared link shows the same view. */
  app.factory("urlQuery", ["$window", function ($window) {
    return {
      get: function (key) { return new URLSearchParams($window.location.search).get(key) || ""; },
      all: function () {
        var out = {};
        new URLSearchParams($window.location.search).forEach(function (value, key) { out[key] = value; });
        return out;
      },
      set: function (params) {
        var qs = new URLSearchParams();
        angular.forEach(params, function (value, key) { if (value) qs.append(key, value); });
        var search = qs.toString();
        $window.history.replaceState(null, "", $window.location.pathname + (search ? "?" + search : ""));
        return search ? "?" + search : "";
      }
    };
  }]);

  app.factory("toast", ["$rootScope", "$timeout", function ($rootScope, $timeout) {
    $rootScope.toasts = [];
    function dismiss(t) {
      var i = $rootScope.toasts.indexOf(t);
      if (i >= 0) $rootScope.toasts.splice(i, 1);
    }
    return {
      dismiss: dismiss,
      show: function (message, type) {
        var t = { message: message, type: type || "success" };
        $rootScope.toasts.push(t);
        $timeout(function () { dismiss(t); }, 4500);
      }
    };
  }]);

  // ----- Shared controllers -----

  /** Work queues (approvals, verification, payments): tabs + table. The page provides the API URL. */
  app.controller("QueueController", ["$scope", "$attrs", "api", "urlQuery", function ($scope, $attrs, api, urlQuery) {
    $scope.load = function (tab) {
      return api.get($attrs.api, { tab: tab }).then(function (data) {
        $scope.data = data;
        $scope.error = null;
        urlQuery.set({ tab: tab ? data.active_tab : "" });
      }, function (err) { $scope.error = err; });
    };

    $scope.load(urlQuery.get("tab"));
  }]);

  // ----- Directives -----

  /** <ul class="errorlist" field-errors="errors.amount"></ul>, hidden when there are none. */
  app.directive("fieldErrors", function () {
    return {
      restrict: "A",
      scope: { messages: "<fieldErrors" },
      template: '<li ng-repeat="m in messages track by $index">[[ m ]]</li>',
      link: function (scope, element) {
        scope.$watch("messages", function (m) { element.toggleClass("ng-hide", !(m && m.length)); });
      }
    };
  });

  /** <span category-icon="e.category"></span>: the category's icon from the page's SVG sprite. */
  app.directive("categoryIcon", function () {
    var known = ["travel", "food", "accommodation", "office_supplies", "training"];
    return {
      restrict: "A",
      scope: { category: "<categoryIcon" },
      template: '<svg class="icon" aria-hidden="true"><use ng-attr-href="#i-cat-[[ key ]]"></use></svg>',
      link: function (scope, element) {
        element.addClass("cat-icon");
        scope.$watch("category", function (c) {
          element.removeClass("cat-" + scope.key);
          scope.key = known.indexOf(c) >= 0 ? c : "other";
          element.addClass("cat-" + scope.key);
        });
      }
    };
  });

  /** Error card shown in place of a page's content when its data can't be loaded. */
  app.directive("loadError", function () {
    return {
      restrict: "E",
      scope: { error: "<" },
      template:
        '<div class="card error-card" style="margin:48px auto" ng-if="error">' +
        '  <h1>[[ error.status === 403 ? "Access denied" : error.status === 404 ? "Not found" : "Something went wrong" ]]</h1>' +
        '  <p>[[ error.message || "Please try again." ]]</p>' +
        '  <a href="/expenses/" class="btn btn-primary">Back to my expenses</a>' +
        '</div>'
    };
  });

  /** Receipt upload zone: click or drag-and-drop. file-drop="upload.file" receives the File;
   *  setting it to null clears the input. */
  app.directive("fileDrop", ["$parse", function ($parse) {
    return {
      restrict: "A",
      link: function (scope, element, attrs) {
        var model = $parse(attrs.fileDrop);
        var input = element[0].querySelector("input[type=file]");

        function update() { scope.$applyAsync(function () { model.assign(scope, input.files[0] || null); }); }

        input.addEventListener("change", update);
        element.on("dragenter dragover", function (e) { e.preventDefault(); element.addClass("dragover"); });
        element.on("dragleave drop", function () { element.removeClass("dragover"); });
        element.on("drop", function (e) {
          e.preventDefault();
          if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; update(); }
        });
        scope.$watch(attrs.fileDrop, function (file) { if (!file) input.value = ""; });
      }
    };
  }]);

  // ----- Filters (Indian locale for money) -----

  var inr2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var inr0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  var relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  var UNITS = [["year", 31536000], ["month", 2592000], ["week", 604800], ["day", 86400], ["hour", 3600], ["minute", 60]];

  /** "YYYY-MM-DD" is a calendar date: parse it as local time, not UTC. */
  function toDate(value) {
    if (!value) return null;
    if (value instanceof Date) return value;
    return /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(value + "T00:00:00") : new Date(value);
  }

  function formatter(options, locale) {
    return function () {
      return function (value) {
        var d = toDate(value);
        return d ? d.toLocaleDateString(locale || "en-GB", options) : "—";
      };
    };
  }

  app.filter("money", function () { return function (v) { return "₹" + inr2.format(Number(v || 0)); }; });
  app.filter("money0", function () { return function (v) { return "₹" + inr0.format(Number(v || 0)); }; });
  app.filter("plural", function () {
    return function (n, word, many) { return n + " " + (n === 1 ? word : many || word + "s"); };
  });
  app.filter("day", formatter({ day: "2-digit", month: "short", year: "numeric" }));
  app.filter("longDay", formatter({ weekday: "long", day: "2-digit", month: "long", year: "numeric" }));
  app.filter("monthName", formatter({ month: "short" }));
  app.filter("monthYear", formatter({ month: "long", year: "numeric" }));
  app.filter("dateTime", ["dayFilter", function (day) {
    return function (value) {
      var d = toDate(value);
      return d ? day(value) + ", " + d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : "—";
    };
  }]);
  app.filter("timeAgo", function () {
    return function (value) {
      var seconds = (toDate(value) - Date.now()) / 1000;
      for (var i = 0; i < UNITS.length; i++) {
        if (Math.abs(seconds) >= UNITS[i][1]) return relative.format(Math.round(seconds / UNITS[i][1]), UNITS[i][0]);
      }
      return "just now";
    };
  });
  app.filter("fileSize", function () {
    return function (bytes) {
      if (bytes < 1024) return bytes + " B";
      if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
      return (bytes / 1048576).toFixed(1) + " MB";
    };
  });
})(window.angular);
