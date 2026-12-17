// An annotation that marks the operations an audit reads.
package org.example.lending.annotations;

import java.lang.annotation.Documented;

/** Marks an operation that the audit log records. */
@Documented
public @interface Audited {
    /** Names the operation in the log. */
    String value() default "";

    /** Tells how much the log keeps, from 1 to 3. */
    int level() default 1;
}
