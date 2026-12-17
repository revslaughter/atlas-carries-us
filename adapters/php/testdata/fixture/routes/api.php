<?php

/**
 * The API routes of the library; Laravel serves them under /api.
 */

use Illuminate\Support\Facades\Route;
use Lending\Http\Controllers\BookController;

Route::apiResource('books', BookController::class)->except(['destroy']);
