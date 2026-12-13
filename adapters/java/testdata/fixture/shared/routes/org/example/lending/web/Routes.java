// The web layer's paths, in a folder that lending-web's build.gradle names.
package org.example.lending.web;

/** Holds the paths of the web layer, so that each sits in one place. */
final class Routes {
    /** The books. */
    static final String BOOKS = "/books";

    /** One item under a collection. */
    static final String ITEM = "/{id}";

    /** Holds constants only. */
    private Routes() {}
}
