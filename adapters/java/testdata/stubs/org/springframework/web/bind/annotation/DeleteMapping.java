// A stand-in for Spring's @DeleteMapping.
package org.springframework.web.bind.annotation;

/** Maps HTTP requests of one method to a handler. */
public @interface DeleteMapping {
    /** The paths. */
    String[] value() default {};

    /** The paths, again. */
    String[] path() default {};
}
