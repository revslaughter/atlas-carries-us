<?php

// Checks a decoded JSON value against the project's JSON Schema, without a
// library. It knows the keywords that schema/atlas.schema.json uses: $ref,
// type, required, properties, additionalProperties, items, enum, const,
// oneOf, minLength, minimum, maximum and pattern.

declare(strict_types=1);

/**
 * Validates values against a JSON Schema that json_decode read as objects.
 */
final class SchemaCheck
{
    /**
     * Returns one message per rule that the value breaks.
     *
     * @return list<string>
     */
    public static function validate(mixed $value, object $schema, object $root, string $path = '$'): array
    {
        if (isset($schema->{'$ref'})) {
            $ref = $schema->{'$ref'};
            $name = substr($ref, strlen('#/$defs/'));
            return self::validate($value, $root->{'$defs'}->$name, $root, $path);
        }
        $errors = [];
        if (isset($schema->type)) {
            $types = is_array($schema->type) ? $schema->type : [$schema->type];
            $ok = false;
            foreach ($types as $t) {
                $ok = $ok || self::isType($value, $t);
            }
            if (!$ok) {
                return ["$path: wants " . implode('|', $types) . ', holds ' . get_debug_type($value)];
            }
        }
        if (property_exists($schema, 'const') && $value !== $schema->const) {
            $errors[] = "$path: wants " . json_encode($schema->const);
        }
        if (isset($schema->enum) && !in_array($value, $schema->enum, true)) {
            $errors[] = "$path: " . json_encode($value) . ' is not one of ' . json_encode($schema->enum);
        }
        if (isset($schema->oneOf)) {
            $passing = 0;
            foreach ($schema->oneOf as $choice) {
                if (self::validate($value, $choice, $root, $path) === []) {
                    $passing++;
                }
            }
            if ($passing !== 1) {
                $errors[] = "$path: matches $passing of the oneOf choices";
            }
        }
        if (is_string($value)) {
            if (isset($schema->minLength) && count(preg_split('//u', $value, -1, PREG_SPLIT_NO_EMPTY) ?: []) < $schema->minLength) {
                $errors[] = "$path: shorter than {$schema->minLength}";
            }
            if (isset($schema->pattern) && preg_match('~' . str_replace('~', '\~', $schema->pattern) . '~u', $value) !== 1) {
                $errors[] = "$path: does not match {$schema->pattern}";
            }
        }
        if (is_int($value) || is_float($value)) {
            if (isset($schema->minimum) && $value < $schema->minimum) {
                $errors[] = "$path: below {$schema->minimum}";
            }
            if (isset($schema->maximum) && $value > $schema->maximum) {
                $errors[] = "$path: above {$schema->maximum}";
            }
        }
        if ($value instanceof stdClass) {
            foreach ($schema->required ?? [] as $key) {
                if (!property_exists($value, $key)) {
                    $errors[] = "$path: lacks $key";
                }
            }
            $props = $schema->properties ?? new stdClass();
            $extra = $schema->additionalProperties ?? true;
            foreach (get_object_vars($value) as $key => $item) {
                if (property_exists($props, (string) $key)) {
                    $errors = [...$errors, ...self::validate($item, $props->$key, $root, "$path.$key")];
                } elseif ($extra === false) {
                    $errors[] = "$path: holds the unknown field $key";
                } elseif ($extra instanceof stdClass) {
                    $errors = [...$errors, ...self::validate($item, $extra, $root, "$path.$key")];
                }
            }
        }
        if (is_array($value) && isset($schema->items)) {
            foreach ($value as $i => $item) {
                $errors = [...$errors, ...self::validate($item, $schema->items, $root, "{$path}[$i]")];
            }
        }
        return $errors;
    }

    /**
     * Reports whether a value has a JSON type, as json_decode gives it.
     */
    private static function isType(mixed $value, string $type): bool
    {
        return match ($type) {
            'object' => $value instanceof stdClass,
            'array' => is_array($value),
            'string' => is_string($value),
            'boolean' => is_bool($value),
            'null' => $value === null,
            'integer' => is_int($value),
            'number' => is_int($value) || is_float($value),
            default => false,
        };
    }
}
