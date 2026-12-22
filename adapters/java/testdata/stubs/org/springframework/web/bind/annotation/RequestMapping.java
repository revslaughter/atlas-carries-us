// A stand-in for Spring's @RequestMapping.
package org.springframework.web.bind.annotation;

/** Maps requests to a class or method. */
public @interface RequestMapping {
    /** The paths. */
    String[] value() default {};

    /** The paths, again. */
    String[] path() default {};

    /** The HTTP methods. */
    RequestMethod[] method() default {};
}
