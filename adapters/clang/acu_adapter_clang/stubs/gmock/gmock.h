// Stands in for GoogleMock when the machine lacks it. See gtest/gtest.h
// beside it.
#pragma once

#include "../gtest/gtest.h"

#define MOCK_METHOD(result, name, params, ...) result name params
#define EXPECT_CALL(object, call) (object).call
#define ON_CALL(object, call) (object).call
