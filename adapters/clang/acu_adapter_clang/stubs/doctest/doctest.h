// Stands in for doctest when the machine lacks it, so that the bodies of
// tests still parse. No program ever compiles or runs it. The adapter
// searches this folder last, so a real doctest wins.
#pragma once

#include "../catch2/catch_test_macros.hpp"

#undef TEST_CASE
#undef SCENARIO
#define TEST_CASE(name) static void ACU_JOIN(acu_test_, __LINE__)()
#define SCENARIO(name) TEST_CASE(name)
#define TEST_CASE_FIXTURE(fixture, name) TEST_CASE_METHOD(fixture, name)
#define DOCTEST_TEST_CASE(name) TEST_CASE(name)
#define DOCTEST_TEST_CASE_FIXTURE(fixture, name) TEST_CASE_METHOD(fixture, name)
#define TEST_SUITE(name) namespace ACU_JOIN(acu_suite_, __LINE__)
#define TEST_SUITE_BEGIN(name) static_assert(true, "")
#define TEST_SUITE_END() static_assert(true, "")
#define SUBCASE(name) if (true)
#define CHECK_EQ(a, b) CHECK((a) == (b))
#define CHECK_NE(a, b) CHECK((a) != (b))
#define CHECK_LT(a, b) CHECK((a) < (b))
#define CHECK_GT(a, b) CHECK((a) > (b))
#define CHECK_LE(a, b) CHECK((a) <= (b))
#define CHECK_GE(a, b) CHECK((a) >= (b))
#define REQUIRE_EQ(a, b) REQUIRE((a) == (b))
#define REQUIRE_NE(a, b) REQUIRE((a) != (b))
#define MESSAGE(...) static_cast<void>(0)
