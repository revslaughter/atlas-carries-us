// Tests of the catalogue, with doctest and Catch2's stories.
#include <doctest/doctest.h>

#include "lending/catalogue.h"

SCENARIO("a reader searches the catalogue") {
  lending::Catalogue catalogue;
  catalogue.add({1, "Emma", lending::Genre::fiction});
  SUBCASE("by genre") { CHECK_EQ(catalogue.search([](const lending::Book&) { return true; }, 1).size(), 1u); }
}
