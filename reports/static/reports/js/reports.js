/** Reports page: applying filters re-loads the data over AJAX (no page reload). */
(function (angular) {
  "use strict";

  angular.module("expenseApp").controller("ReportController", ["$scope", "$attrs", "api", "urlQuery",
    function ($scope, $attrs, api, urlQuery) {
      $scope.errors = {};

      function load(params) {
        $scope.params = params;
        return api.get($attrs.api, params).then(function (data) {
          // Month labels show the year on the first bar and on every January
          data.monthly.months.forEach(function (m, i) {
            var d = new Date(m.month + "T00:00:00");
            m.year = String(d.getFullYear()).slice(2);
            m.showYear = i === 0 || d.getMonth() === 0;
          });
          $scope.data = data;
          $scope.kpis = data.kpis;
          $scope.error = null;
          $scope.errors = {};
          $scope.queryString = urlQuery.set(params);
        }, function (err) {
          if (err.status === 400) $scope.errors = err.errors;  // invalid filters: show under the fields
          else $scope.error = err;
        });
      }

      $scope.apply = function (form) {
        var params = {};
        new FormData(form).forEach(function (value, key) { params[key] = value; });
        load(params);
      };

      load(urlQuery.all());
    }]);
})(window.angular);
