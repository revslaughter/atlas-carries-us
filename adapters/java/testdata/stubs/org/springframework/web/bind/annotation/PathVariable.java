// A stand-in for Spring's @PathVariable.
package org.springframework.web.bind.annotation;

/** Binds a parameter to a part of the path. */
public @interface PathVariable {
    /** The part's name. */
    String value() default "";
}
