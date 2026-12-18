/** Login page: posts the form; the server validates it and returns where to go next. */
angular.module("expenseApp").controller("LoginController", ["$scope", "submitForm", function ($scope, submitForm) {
  $scope.errors = {};
  $scope.ui = { showPassword: false };

  $scope.submit = function (form) {
    submitForm($scope, "/api/auth/login/", form);
  };
}]);
