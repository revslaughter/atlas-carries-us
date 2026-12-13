// A compact source file: the JDK 25 launcher runs it without a class.

/** Prints how many books a new library holds. */
void main() {
    System.out.println(count());
}

/** Counts the books of a new library. */
int count() {
    return new org.example.lending.Library().find("", 100).size();
}
