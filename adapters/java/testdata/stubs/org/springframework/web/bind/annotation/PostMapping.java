// A stand-in for Spring's @PostMapping.
package org.springframework.web.bind.annotation;

/** Maps HTTP requests of one method to a handler. */
public @interface PostMapping {
    /** The paths. */
    String[] value() default {};

    /** The paths, again. */
    String[] path() default {};
}
