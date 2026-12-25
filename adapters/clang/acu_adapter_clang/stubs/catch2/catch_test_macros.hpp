// Stands in for Catch2 when the machine lacks it, so that the bodies of
// tests still parse. No program ever compiles or runs it. The adapter
// searches this folder last, so a real Catch2 wins.
#pragma once

#define ACU_JOIN2(a, b) a##b
#define ACU_JOIN(a, b) ACU_JOIN2(a, b)
#define TEST_CASE(...) static void ACU_JOIN(acu_test_, __LINE__)()
#define SCENARIO(...) TEST_CASE(__VA_ARGS__)
#define TEST_CASE_METHOD(fixture, ...)                    \
  struct ACU_JOIN(acu_fixture_, __LINE__) : fixture {     \
    void test();                                          \
  };                                                      \
  void ACU_JOIN(acu_fixture_, __LINE__)::test()
#define TEMPLATE_TEST_CASE(name, tags, ...) \
  template <typename TestType>              \
  static void ACU_JOIN(acu_test_, __LINE__)()
#define SECTION(...) if (true)
#define GIVEN(...) if (true)
#define WHEN(...) if (true)
#define THEN(...) if (true)
#define AND_GIVEN(...) if (true)
#define AND_WHEN(...) if (true)
#define AND_THEN(...) if (true)
#define REQUIRE(...) static_cast<void>(__VA_ARGS__)
#define REQUIRE_FALSE(...) static_cast<void>(__VA_ARGS__)
#define CHECK(...) static_cast<void>(__VA_ARGS__)
#define CHECK_FALSE(...) static_cast<void>(__VA_ARGS__)
#define REQUIRE_THROWS(...) static_cast<void>(__VA_ARGS__)
#define REQUIRE_THROWS_AS(expression, type) static_cast<void>(expression)
#define REQUIRE_THROWS_WITH(expression, matcher) static_cast<void>(expression)
#define REQUIRE_NOTHROW(...) static_cast<void>(__VA_ARGS__)
#define REQUIRE_THAT(value, matcher) static_cast<void>(value)
#define CHECK_THROWS(...) static_cast<void>(__VA_ARGS__)
#define CHECK_THROWS_AS(expression, type) static_cast<void>(expression)
#define CHECK_NOTHROW(...) static_cast<void>(__VA_ARGS__)
#define CHECK_THAT(value, matcher) static_cast<void>(value)
#define INFO(...) static_cast<void>(0)
#define CAPTURE(...) static_cast<void>(0)
#define WARN(...) static_cast<void>(0)
#define FAIL(...) static_cast<void>(0)
#define SUCCEED(...) static_cast<void>(0)
