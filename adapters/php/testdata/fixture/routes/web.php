<?php

/**
 * The web routes of the library, as Laravel reads them.
 */

use Illuminate\Support\Facades\Route;
use Lending\Http\Controllers\BookController;
use Lending\Http\Controllers\LoanController;
use Lending\Http\Controllers\MemberController;

Route::get('/', [BookController::class, 'index'])->name('home');
Route::get('books/{id}', [BookController::class, 'show'])->name('books.show');
Route::post('books/{id}/loans', LoanController::class);
Route::match(['get', 'post'], 'search', 'BookController@search');

Route::prefix('admin')->middleware('auth')->group(function () {
    Route::resource('books', BookController::class)->only(['index', 'store', 'update', 'destroy']);
});

Route::group(['prefix' => 'members'], function () {
    Route::controller(MemberController::class)->group(function () {
        Route::get('/', 'list');
        Route::get('{member}', 'show');
    });
});

Route::view('about', 'about');
Route::get('ping', fn () => 'pong');
