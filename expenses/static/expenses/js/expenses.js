/**
 * Expense pages: My Expenses list, submit / respond form, and expense detail.
 * API URLs come from the page (data-* attributes rendered by the server).
 *
 * Values the template writes to (ng-model, file picker, toggles) live inside objects
 * such as $scope.fields, so they still reach the controller from inside ng-if blocks.
 */
(function (angular) {
  "use strict";

  var app = angular.module("expenseApp");

  /** "YYYY-MM-DD" -> Date (input[type=date] with ng-model needs a Date). */
  function localDate(iso) { return iso ? new Date(iso + "T00:00:00") : null; }

  app.controller("ExpenseListController", ["$scope", "$attrs", "api", "urlQuery",
    function ($scope, $attrs, api, urlQuery) {
      $scope.tabs = [
        { key: "", label: "All", count: "count" },
        { key: "pending", label: "Pending", count: "pending_count" },
        { key: "info_requested", label: "Needs info", count: "info_requested_count" },
        { key: "approved", label: "Approved", count: "approved_count" },
        { key: "verified", label: "Verified", count: "verified_count" },
        { key: "paid", label: "Paid", count: "paid_count" },
        { key: "rejected", label: "Rejected", count: "rejected_count" }
      ];

      $scope.load = function (status) {
        return api.get($attrs.api, { status: status }).then(function (data) {
          $scope.data = data;
          urlQuery.set({ status: data.status });
        }, function (err) { $scope.error = err; });
      };

      $scope.load(urlQuery.get("status"));
    }]);

  /** New expense (create) or answer to a manager's info request (respond: data-load is set). */
  app.controller("ExpenseFormController", ["$scope", "$attrs", "api", "submitForm",
    function ($scope, $attrs, api, submitForm) {
      $scope.errors = {};
      $scope.fields = { date: localDate($attrs.today) };
      $scope.upload = { file: null };

      if ($attrs.load) {
        api.get($attrs.load).then(function (detail) {
          $scope.expense = detail.expense;
          $scope.info = detail.info_request;
          $scope.fields = {
            amount: Number(detail.expense.amount),
            date: localDate(detail.expense.date),
            category: detail.expense.category,
            description: detail.expense.description
          };
        }, function (err) { $scope.error = err; });
      }

      // Receipt preview (image thumbnail or file extension)
      $scope.$watch("upload.file", function (file) {
        if ($scope.preview && $scope.preview.url) URL.revokeObjectURL($scope.preview.url);
        if (!file) { $scope.preview = null; return; }
        var ext = file.name.split(".").pop().toLowerCase();
        $scope.preview = { ext: ext, url: ["jpg", "jpeg", "png"].indexOf(ext) >= 0 ? URL.createObjectURL(file) : null };
      });

      $scope.submit = function (form) {
        submitForm($scope, $attrs.submit, form);
      };
    }]);

  /** Expense detail. The action forms on this page are only rendered for users allowed to use them. */
  app.controller("ExpenseDetailController", ["$scope", "$attrs", "api", "submitForm",
    function ($scope, $attrs, api, submitForm) {
      $scope.errors = {};
      $scope.choice = { decision: "" };

      api.get($attrs.api).then(function (detail) {
        $scope.detail = detail;
        $scope.expense = detail.expense;
        $scope.allChecksPassed = (detail.checks || []).every(function (c) { return c.passed; });
      }, function (err) { $scope.error = err; });

      $scope.submit = function (url, form) {
        submitForm($scope, url, form);
      };
    }]);
})(window.angular);
