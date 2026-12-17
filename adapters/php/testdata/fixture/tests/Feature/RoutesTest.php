<?php

/**
 * Feature tests of the web routes, for Pest.
 */

use Lending\Domain\Status;
use Lending\Library;

it('lists the shelf', function () {
    expect(Library::demo(['Emma'])->shelf())->toBe(['EMMA (b-0)']);
});

test('a new book sits on the shelf', fn () => expect(Status::DEFAULT->lendable())->toBeTrue());

describe('loans', function () {
    it('counts no overdue loans at first', function () {
        expect(Library::demo([])->overdue())->toBe(0);
    })->with([1, 2]);
});
