// A small stand-in for a test framework, so that the fixture needs nothing
// outside the repository. It spells its macros as GoogleTest and Catch2 do;
// the fixture never runs.
#pragma once

#define TEST(suite, name) void suite##_##name##_Test()
#define TEST_F(fixture, name) struct fixture##_##name##_Test : fixture { void TestBody(); }; void fixture##_##name##_Test::TestBody()
#define TEST_CASE_NAME2(line) test_case_##line
#define TEST_CASE_NAME(line) TEST_CASE_NAME2(line)
#define TEST_CASE(...) static void TEST_CASE_NAME(__LINE__)()
#define EXPECT_TRUE(cond) (void)(cond)
#define REQUIRE(cond) (void)(cond)
