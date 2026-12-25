// Stands in for GoogleTest when the machine lacks it, so that the bodies of
// tests still parse. It declares only what a test's body needs to read; no
// program ever compiles or runs it. The adapter searches this folder last,
// so a real GoogleTest wins.
#pragma once

#include <string>
#include <tuple>

namespace testing {
struct AssertionResult {
  AssertionResult(bool);
  template <typename T> AssertionResult& operator<<(const T&);
  operator bool() const;
};
struct Message {
  template <typename T> Message& operator<<(const T&);
};
class Test {
 public:
  virtual ~Test();
  virtual void SetUp();
  virtual void TearDown();
  static void SetUpTestSuite();
  static void TearDownTestSuite();
};
template <typename T> class TestWithParam : public Test {
 public:
  using ParamType = T;
  static const T& GetParam();
};
template <typename... T> struct Types {};
AssertionResult AssertionSuccess();
AssertionResult AssertionFailure();
void InitGoogleTest(int* argc, char** argv);
template <typename... T> int Values(const T&...);
template <typename... T> int ValuesIn(const T&...);
template <typename... T> int Combine(const T&...);
template <typename T> int Range(T, T);
int Bool();
namespace internal {
template <typename... T> Message Check(const T&...);
}  // namespace internal
}  // namespace testing
int RUN_ALL_TESTS();

#define ACU_TEST(suite, name, base)              \
  class suite##_##name##_Test : public base {    \
   public:                                       \
    void TestBody();                             \
  };                                             \
  void suite##_##name##_Test::TestBody()
#define TEST(suite, name) ACU_TEST(suite, name, ::testing::Test)
#define TEST_F(fixture, name) ACU_TEST(fixture, name, fixture)
#define TEST_P(fixture, name) ACU_TEST(fixture, name, fixture)
#define TYPED_TEST_SUITE(suite, ...) using suite##_Types = __VA_ARGS__
#define TYPED_TEST_SUITE_P(suite) static_assert(true, "")
#define TYPED_TEST(suite, name)                            \
  template <typename TypeParam>                            \
  class suite##_##name##_Test : public suite<TypeParam> {  \
   public:                                                 \
    using TestFixture = suite<TypeParam>;                  \
    void TestBody();                                       \
  };                                                       \
  template <typename TypeParam>                            \
  void suite##_##name##_Test<TypeParam>::TestBody()
#define TYPED_TEST_P(suite, name) TYPED_TEST(suite, name)
#define REGISTER_TYPED_TEST_SUITE_P(...) static_assert(true, "")
#define INSTANTIATE_TYPED_TEST_SUITE_P(...) static_assert(true, "")
#define INSTANTIATE_TEST_SUITE_P(...) static_assert(true, "")

#define ACU_CHECK(...) ::testing::internal::Check(__VA_ARGS__)
#define EXPECT_TRUE(...) ACU_CHECK(static_cast<bool>(__VA_ARGS__))
#define EXPECT_FALSE(...) ACU_CHECK(static_cast<bool>(__VA_ARGS__))
#define EXPECT_EQ(a, b) ACU_CHECK((a) == (b))
#define EXPECT_NE(a, b) ACU_CHECK((a) != (b))
#define EXPECT_LT(a, b) ACU_CHECK((a) < (b))
#define EXPECT_LE(a, b) ACU_CHECK((a) <= (b))
#define EXPECT_GT(a, b) ACU_CHECK((a) > (b))
#define EXPECT_GE(a, b) ACU_CHECK((a) >= (b))
#define EXPECT_STREQ(a, b) ACU_CHECK(a, b)
#define EXPECT_STRNE(a, b) ACU_CHECK(a, b)
#define EXPECT_FLOAT_EQ(a, b) ACU_CHECK(a, b)
#define EXPECT_DOUBLE_EQ(a, b) ACU_CHECK(a, b)
#define EXPECT_NEAR(a, b, c) ACU_CHECK(a, b, c)
#define EXPECT_THROW(statement, type) \
  [&] {                               \
    try {                             \
      statement;                      \
    } catch (const type&) {           \
    }                                 \
  }()
#define EXPECT_ANY_THROW(statement) [&] { statement; }()
#define EXPECT_NO_THROW(statement) [&] { statement; }()
#define EXPECT_DEATH(statement, matcher) [&] { statement; }()
#define EXPECT_THAT(value, matcher) ACU_CHECK(value)
#define ASSERT_TRUE(...) EXPECT_TRUE(__VA_ARGS__)
#define ASSERT_FALSE(...) EXPECT_FALSE(__VA_ARGS__)
#define ASSERT_EQ(a, b) EXPECT_EQ(a, b)
#define ASSERT_NE(a, b) EXPECT_NE(a, b)
#define ASSERT_LT(a, b) EXPECT_LT(a, b)
#define ASSERT_LE(a, b) EXPECT_LE(a, b)
#define ASSERT_GT(a, b) EXPECT_GT(a, b)
#define ASSERT_GE(a, b) EXPECT_GE(a, b)
#define ASSERT_STREQ(a, b) EXPECT_STREQ(a, b)
#define ASSERT_STRNE(a, b) EXPECT_STRNE(a, b)
#define ASSERT_FLOAT_EQ(a, b) EXPECT_FLOAT_EQ(a, b)
#define ASSERT_DOUBLE_EQ(a, b) EXPECT_DOUBLE_EQ(a, b)
#define ASSERT_NEAR(a, b, c) EXPECT_NEAR(a, b, c)
#define ASSERT_THROW(statement, type) EXPECT_THROW(statement, type)
#define ASSERT_ANY_THROW(statement) EXPECT_ANY_THROW(statement)
#define ASSERT_NO_THROW(statement) EXPECT_NO_THROW(statement)
#define ASSERT_DEATH(statement, matcher) EXPECT_DEATH(statement, matcher)
#define ASSERT_THAT(value, matcher) EXPECT_THAT(value, matcher)
#define SUCCEED() ::testing::Message()
#define FAIL() ::testing::Message()
#define ADD_FAILURE() ::testing::Message()
#define GTEST_SKIP() ::testing::Message()
#define SCOPED_TRACE(message) (void)(message)
